import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from repair_video_tags import repair
from test_ai_upload_tags import TAGS


class SavedTagRepairTests(unittest.TestCase):
    def test_preflight_repairs_old_song_persists_result_and_reuses_valid_tags(self):
        with tempfile.TemporaryDirectory() as directory:
            previous = os.getcwd()
            os.chdir(directory)
            self.addCleanup(os.chdir, previous)
            path = Path('output/episode/song.json')
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps({'title':'Turtle', 'lyrics':'Turtle dances', 'tags':[]}))
            with patch('rhyme_writer.request_json', side_effect=[{'tags':[]}, {'tags':TAGS}]) as model:
                self.assertFalse(repair('episode', check=True))
                model.assert_not_called()
                self.assertTrue(repair('episode'))
                saved = path.read_text()
                self.assertEqual(json.loads(saved)['tags'], TAGS)
                self.assertTrue(repair('episode', check=True))
                self.assertTrue(repair('episode'))
                self.assertEqual(path.read_text(), saved)
                self.assertEqual(model.call_count, 2)


    def test_metadata_repair_keeps_previously_verified_media_current(self):
        with tempfile.TemporaryDirectory() as directory:
            previous = os.getcwd()
            os.chdir(directory)
            self.addCleanup(os.chdir, previous)
            path = Path('output/episode/song.json')
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps({'title':'Turtle', 'lyrics':'Turtle dances', 'tags':[]}))
            with patch('rhyme_writer.request_json', return_value={'tags':TAGS}), \
                    patch('motion_video.render_is_current', return_value=True), \
                    patch('motion_video.render_identity', return_value={'sources':{'song.json':'new-hash'}}):
                repair('episode')
            self.assertEqual(json.loads((path.parent/'render-state.json').read_text()),
                             {'sources':{'song.json':'new-hash'}})
