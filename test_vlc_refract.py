import io
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import services
import updates
import vlc_refract
from names import MediaName, identify


def item(position, state="playing", key="a", duration=6000, name="Dune (2021).mkv"):
    return {"key": key, "name": name, "folder": "/films", "state": state,
            "position": position, "duration": duration}


def play(session, start, seconds, now=0, **kwargs):
    events = []
    for step in range(0, seconds + 1, 10):
        events += session.update(item(start + step, **kwargs), now + step)
    return events


class Names(unittest.TestCase):
    def test_film(self):
        self.assertEqual(MediaName("Dune Part Two", 2024), identify("", "Dune.Part.Two.2024.2160p.WEB-DL.mkv"))
        self.assertEqual(MediaName("2001 A Space Odyssey", 1968), identify("", "2001 A Space Odyssey (1968).mkv"))

    def test_episode(self):
        self.assertEqual(MediaName("Silo", None, 2, 3), identify("", "Silo.S02E03.MULTI.1080p.mkv"))
        self.assertEqual(MediaName("Silo", None, 2, 3), identify("/tv/Silo/Saison 2", "03.mkv"))
        self.assertEqual(MediaName("Silo", None, 1, 1), identify("/tv/Silo/Season 1", "S01E01.mkv"))


class Sessions(unittest.TestCase):
    def test_pause_sends_position(self):
        session = vlc_refract.Session()
        self.assertEqual([], play(session, 0, 100))
        events = session.update(item(100, "paused"), 110)
        self.assertEqual(["progress"], [e["kind"] for e in events])
        self.assertEqual([], session.update(item(100, "paused"), 120))

    def test_closing_vlc_sends_position(self):
        session = vlc_refract.Session()
        play(session, 0, 100)
        self.assertEqual([100], [e["position"] for e in session.update(None, 110)])

    def test_watched_once_and_no_position_after(self):
        session = vlc_refract.Session()
        events = play(session, 5200, 400)
        self.assertEqual(["watched"], [e["kind"] for e in events])
        self.assertEqual([], session.update(None, 500))

    def test_the_end_of_a_film_already_marked_is_not_a_second_viewing(self):
        evening = play(vlc_refract.Session(), 0, 5600)[-1]
        marked = {vlc_refract.title_key(vlc_refract.media_of(evening)): 0}
        self.assertFalse(vlc_refract.already_counted(evening, {}))
        the_end = play(vlc_refract.Session(), 5650, 300)[-1]
        self.assertTrue(vlc_refract.already_counted(the_end, marked))
        self.assertFalse(vlc_refract.already_counted(the_end, {}))    # le début vu ailleurs, sur la télé
        self.assertFalse(vlc_refract.already_counted({**the_end, "at": 31 * 86400}, marked))  # un mois après
        self.assertFalse(vlc_refract.already_counted(evening, marked))   # le film entier revu

    def test_jumping_to_the_end_is_not_watched(self):
        session = vlc_refract.Session()
        session.update(item(0), 0)
        self.assertEqual([], session.update(item(5900), 10))
        self.assertEqual([], session.update(None, 20))

    def test_short_look_keeps_the_tv_position(self):
        session = vlc_refract.Session()
        play(session, 0, 30)
        self.assertEqual([], session.update(None, 40))

    def test_music_and_trailers_ignored(self):
        for kwargs in ({"name": "chanson.mp3"}, {"duration": 120}):
            session = vlc_refract.Session()
            play(session, 0, 100, **kwargs)
            self.assertEqual([], session.update(None, 110))


class Settings(unittest.TestCase):
    def test_vlc_port(self):
        with tempfile.NamedTemporaryFile("w") as settings:
            settings.write("#http-port=1\nhttp-port=9090\n")
            settings.flush()
            self.assertEqual(9090, services.vlc_port(settings.name))
        self.assertEqual(8080, services.vlc_port("/inexistant"))


class Matching(unittest.TestCase):
    def test_pick(self):
        dune = {"id": 1, "title": "Dune", "release_date": "2021-09-15", "vote_count": 9000}
        old = {"id": 2, "title": "Dune", "release_date": "1984-12-14", "vote_count": 3000}
        self.assertEqual(1, services.pick([dune, old], MediaName("Dune", 2021)))
        self.assertIsNone(services.pick([dune, old], MediaName("Dune")))
        self.assertIsNone(services.pick([dune], MediaName("Dune Messiah")))


class Resume(unittest.TestCase):
    def test_newer_position_from_elsewhere(self):
        self.assertEqual(1200, vlc_refract.resume_point(item(0), (1200, 500), 100))
        self.assertEqual(1200, vlc_refract.resume_point(item(3000), (1200, 500), 0))

    def test_no_jump(self):
        for found, last_seen, position in ((None, 0, 0), ((1200, 500), 480, 0), ((1200, 500), 900, 0),
                                           ((1200, 500), 0, 1190), ((5900, 500), 0, 0)):
            self.assertIsNone(vlc_refract.resume_point(item(position), found, last_seen))

    def test_reads_refract_entries(self):
        entry = {"show": {"ids": {"tmdb": 7}}, "episode": {"season": 1, "number": 2},
                 "position_seconds": 90, "updated_at": {"local": "2026-12-28T15:00:00", "tz": "Europe/Paris"}}
        film = {"movie": {"ids": {"tmdb": 7}}, "position_seconds": 40, "updated_at": "2026-12-28T14:00:00Z"}
        with mock.patch.object(services, "_api", return_value={"data": [entry, film]}):
            refract = services.Refract("k")
            self.assertEqual((90, 1798466400.0), refract.resume(7, 1, 2))
            self.assertEqual((40, 1798466400.0), refract.resume(7, None, None))
            self.assertIsNone(refract.resume(7, 1, 3))


class Updates(unittest.TestCase):
    def test_version_numbers(self):
        self.assertEqual((1, 10, 0), updates.number("v1.10.0"))
        self.assertGreater(updates.number("1.10.0"), updates.number("1.9.3"))
        self.assertIsNone(updates.number("beta"))
        self.assertIsNotNone(updates.number(updates.VERSION))

    def test_notifies_once_per_version_and_day(self):
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(updates, "STATE", Path(folder) / "update.json"), \
                mock.patch.object(updates.i18n, "setting", return_value=True), \
                mock.patch.object(updates, "latest", return_value=(9, 0, 0)) as latest, \
                mock.patch.object(updates, "notify") as notify:
            for now in (100000, 100010, 100000 + updates.EVERY + 1):
                updates.check(now)
            self.assertEqual((2, 1), (latest.call_count, notify.call_count))


class History(unittest.TestCase):
    def test_lists_what_was_sent_from_the_log(self):
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "tool.log"
            log.write_text("2026-12-28 16:10:04,744 Sent: Silo S02E03, resume at 136 s\n"
                           "2026-12-28 16:11:00,000 Waiting for VLC\n"
                           "2026-12-29 15:38:28,835 Envoyé : Dune (2021), vu\n", encoding="utf-8")
            with mock.patch.object(vlc_refract, "LOG", log), mock.patch.object(vlc_refract, "tr", lambda fr, en: en):
                self.assertEqual(["2026-12-28 16:10  Silo S02E03, paused at 2:16",
                                  "2026-12-29 15:38  Dune (2021), watched"], vlc_refract.history(20))
                self.assertEqual(1, len(vlc_refract.history(1)))


class Delivery(unittest.TestCase):
    def event(self, kind, season=None):
        return {"id": "x", "kind": kind, "at": time.time(), "file": "f.mkv", "title": "T", "year": None,
                "season": season, "episode": 2 if season else None, "position": 10, "duration": 1000}

    def calls(self, event):
        with mock.patch.object(services, "_api", return_value={}) as api:
            services.Refract("k").send(event, "r1")
        return [(c.args[2], c.args[0].removeprefix(services.REFRACT)) for c in api.call_args_list]

    def test_paths(self):
        self.assertEqual([("PUT", "/progress/movies/r1")], self.calls(self.event("progress")))
        self.assertEqual([("POST", "/history/movies"), ("DELETE", "/progress/movies/r1")],
                         self.calls(self.event("watched")))
        self.assertEqual([("PUT", "/history/episodes/r1/1/2"), ("DELETE", "/progress/episodes/r1/1/2")],
                         self.calls(self.event("watched", 1)))

    def test_network_failure_is_kept(self):
        with mock.patch.object(services, "tmdb_id", side_effect=services.Retry("réseau")):
            self.assertFalse(vlc_refract.deliver(self.event("watched"), None, "k"))

    def test_refused_key_waits_for_another_one(self):
        """Une heure de boucle, une clé refusée, puis la clé changée."""
        clock, tried, keys = [0], [], {"vlc": "p", "refract": "old", "tmdb": "t"}
        done = type("Done", (Exception,), {})

        def sleep(seconds):
            clock[0] += seconds
            if clock[0] == 1800:
                keys["refract"] = "new"
            if clock[0] > 3000:
                raise done

        def send(event, refract, tmdb_key):
            tried.append((clock[0], refract.headers["Authorization"]))
            if refract.headers["Authorization"] == "Bearer old":
                raise services.KeyRefused("HTTP 401")
            return True

        queue = [self.event("watched")]
        with mock.patch.object(services, "secret", side_effect=keys.get), \
                mock.patch.object(services.Vlc, "now_playing", return_value=None), \
                mock.patch.object(vlc_refract, "vlc_is_open", return_value=False), \
                mock.patch.object(vlc_refract, "load_queue", return_value=queue), \
                mock.patch.object(vlc_refract, "load_times", return_value={}), \
                mock.patch.object(vlc_refract, "save_queue"), \
                mock.patch.object(vlc_refract, "deliver", side_effect=send), \
                mock.patch.object(updates, "check"), mock.patch.object(updates, "notify") as notify, \
                mock.patch.object(vlc_refract.time, "time", side_effect=lambda: clock[0]), \
                mock.patch.object(vlc_refract.time, "sleep", side_effect=sleep), \
                self.assertLogs("vlc-refract"), self.assertRaises(done):
            vlc_refract.run(False, 8080, 10)
        self.assertEqual([(0, "Bearer old"), (1800, "Bearer new")], tried)
        self.assertEqual(([], 1), (queue, notify.call_count))

    def test_only_a_refused_key_stops_the_retries(self):
        for code, expected in ((401, services.KeyRefused), (403, services.KeyRefused), (503, services.Retry)):
            error = services.urllib.error.HTTPError("https://getrefract.app/v1/me", code, "", {}, io.BytesIO())
            with mock.patch.object(services, "_http", side_effect=error):
                with self.assertRaises(services.Retry) as raised:
                    services._api("https://getrefract.app/v1/me", {})
            self.assertIs(expected, type(raised.exception))
            error.close()

    def test_watched_replaces_pending_position(self):
        queue = []
        vlc_refract.enqueue(queue, self.event("progress"))
        vlc_refract.enqueue(queue, self.event("watched"))
        self.assertEqual(["watched"], [e["kind"] for e in queue])


if __name__ == "__main__":
    unittest.main()
