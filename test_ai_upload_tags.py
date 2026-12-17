import copy
import unittest
from unittest.mock import patch
from upload_metadata import ensure_ai_tags, fixed_metadata, validate_tags

TAGS = ['baby turtle dance', 'garden colors', 'kids rhymes', 'animal song',
        'nursery rhymes', 'toddler music', 'dance along', 'learning colors']

class AiTagsTests(unittest.TestCase):
    def test_model_receives_actual_story_and_saved_tags_are_reused(self):
        song = {'title':'Turtle Finds Blue Flowers', 'story_summary':'A turtle explores a garden.',
                'description':'A turtle explores a garden and discovers blue flowers.', 'lyrics':'Little turtle finds blue flowers'}
        with patch('rhyme_writer.request_json', return_value={'tags':TAGS}) as model:
            ensure_ai_tags(song)
            saved = copy.deepcopy(song)
            ensure_ai_tags(song)
            model.assert_called_once()
            self.assertIn(song['lyrics'], model.call_args.args[1])
            self.assertEqual(song, saved)
            self.assertEqual(fixed_metadata('video', song)['tags'], TAGS)
            self.assertEqual(fixed_metadata('shorts', song)['tags'], TAGS)
            song['lyrics'] = 'A bunny learns to clap'
            ensure_ai_tags(song)
            self.assertEqual(model.call_count, 2)

    def test_blank_legacy_or_invalid_tags_cannot_silently_upload(self):
        song = {'title':'Turtle', 'description':'A turtle dances in a colorful garden.', 'lyrics':'Turtle dances', 'tags':[]}
        with patch('rhyme_writer.request_json', return_value={'tags':TAGS}) as model:
            self.assertEqual(fixed_metadata('video', song)['tags'], TAGS)
            model.assert_called_once()
        for tags in [[], ['x'] * 8, ['x' * 41] * 8, ['a,b'] * 8]:
            with self.assertRaises(ValueError): validate_tags(tags)
        self.assertEqual(validate_tags(TAGS + ['Kids Rhymes']), TAGS)

    def test_failed_model_leaves_no_generated_marker_or_blank_replacement(self):
        song = {'title':'Turtle', 'lyrics':'A happy turtle', 'tags':['legacy']}
        with patch('rhyme_writer.request_json', side_effect=RuntimeError('model failed')):
            with self.assertRaises(RuntimeError): ensure_ai_tags(song)
        self.assertNotIn('tag_generation', song)
        self.assertEqual(song['tags'], ['legacy'])


    def test_empty_invalid_and_missing_model_lists_regenerate_with_fresh_seeds(self):
        song = {'title':'Turtle', 'lyrics':'Turtle dances'}
        with patch('rhyme_writer.request_json', side_effect=[
            {'tags':[]}, {'tags':['duplicate'] * 8}, {}, {'tags':TAGS},
        ]) as model:
            ensure_ai_tags(song)
        self.assertEqual(song['tags'], TAGS)
        self.assertEqual(song['tag_generation']['generation_attempts'], 4)
        self.assertEqual(len({call.args[2] for call in model.call_args_list}), 4)

    def test_corrupt_cached_tags_regenerate_instead_of_failing(self):
        song = {'title':'Turtle', 'lyrics':'Turtle dances'}
        with patch('rhyme_writer.request_json', return_value={'tags':TAGS}) as model:
            ensure_ai_tags(song)
            song['tags'] = []
            ensure_ai_tags(song)
        self.assertEqual(model.call_count, 2)
        self.assertEqual(song['tags'], TAGS)

    def test_persistent_invalid_output_has_a_finite_retry_limit(self):
        song = {'title':'Turtle', 'lyrics':'Turtle dances'}
        with patch('rhyme_writer.request_json', return_value={'tags':[]}) as model:
            with self.assertRaisesRegex(ValueError, 'four generation attempts'):
                ensure_ai_tags(song)
        self.assertEqual(model.call_count, 4)
        self.assertNotIn('tag_generation', song)
