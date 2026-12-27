"""Episode copy must reach the upload and thumbnail without fixed overrides."""
import copy
import unittest
from unittest.mock import patch
from upload_metadata import episode_metadata,metadata_novelty_reason
from song_images import episode_thumbnail_prompt
from test_rhyme_writer import fake_model
from rhyme_writer import write_rhyme

class EpisodePackagingTests(unittest.TestCase):
 def test_public_copy_changes_with_the_actual_episode_and_shorts_suffix_is_idempotent(self):
  first={'title':'Turtle Finds Blue Flowers','description':'A baby turtle learns garden colors with friends.',
         'tags':['turtle dance','garden colors','baby animals','kids songs','nursery rhymes'],'tag_generation':{'backend':'local-qwen-cpu'}}
  second=dict(first,title='Bunny Shares A Golden Seed',description='A baby bunny shares a golden seed and waters the meadow.')
  for kind in ['video','shorts']:
   a=episode_metadata(kind,first);b=episode_metadata(kind,second)
   self.assertNotEqual(a['title'],b['title']);self.assertNotEqual(a['description'],b['description'])
   self.assertNotIn('Dodi Dodi',a['description'])
  short=dict(first,**episode_metadata('shorts',first))
  self.assertEqual(episode_metadata('shorts',short)['title'].count('#Shorts'),1)
 def test_title_punctuation_case_and_word_reordering_cannot_hide_duplicates(self):
  history=[{'title':'Turtle Finds Blue Flowers!'}]
  for title in ['TURTLE FINDS BLUE FLOWERS','Blue Flowers Turtle Finds']:
   self.assertEqual(metadata_novelty_reason({'title':title},history),'repeated_public_title')
  self.assertEqual(metadata_novelty_reason({'title':'Turtle Finds Blue Flowers Songs'},[{'title':'Turtle Finds Blue Flowers Song'}]),'repeated_public_title')
 def test_description_copy_and_tiny_edits_are_rejected_but_distinct_story_is_allowed(self):
  text='A baby turtle follows blue flowers beside the stream and learns garden colors with two cheerful toddler friends.'
  history=[{'title':'Turtle Color Song','description':text}]
  self.assertEqual(metadata_novelty_reason({'title':'New Title','description':text.replace('cheerful','happy')},history),'repeated_public_description')
  self.assertIsNone(metadata_novelty_reason({'title':'Bunny Shares A Seed','description':'Bunny plants a golden seed, waters it and shares new daisies with a gentle lamb.'},history))
 def test_duplicate_metadata_is_rejected_before_spending_on_verse_generation(self):
  calls=[]
  def model(schema,prompt,seed,budget=2600):
   if set(schema['properties'])=={'title','description'}:
    calls.append('metadata');return {'title':'Baby Elephant Finds Garden Shells','description':'A new baby elephant waves to a teal turtle as they discover shells beside a peach garden stream.'}
   result=fake_model(schema,prompt,seed,budget)
   if 'chapters' in schema['properties']:
    result['description']='Repeated story description.' if not calls else 'A new baby elephant waves to a teal turtle as they discover shells beside a peach garden stream.'
    calls.append('outline')
   else:calls.append('verse')
   return result
  with patch('rhyme_writer.request_json',side_effect=model):
   story=write_rhyme('2026-12-17','new-episode',240,[{'description':'Repeated story description.'}],verse_count=4)
  self.assertEqual(calls,['outline','metadata','verse'])
  self.assertNotEqual(story['outline']['description'],'Repeated story description.')
 def test_persistent_duplicate_copy_stops_after_three_outline_attempts(self):
  def model(schema,prompt,seed,budget=2600):
   if set(schema['properties'])=={'title','description'}:return {'title':'Baby Elephant Finds Shells','description':'Repeated story description.'}
   self.assertIn('chapters',schema['properties'])
   result=fake_model(schema,prompt,seed,budget);result['description']='Repeated story description.';return result
  with patch('rhyme_writer.request_json',side_effect=model) as ask:
   with self.assertRaises(Exception):write_rhyme('2026-12-17','duplicate',240,[{'description':'Repeated story description.'}],verse_count=4)
  self.assertEqual(ask.call_count,12)
 def test_thumbnail_uses_this_cast_and_story_action_instead_of_fixed_five_children(self):
  song={'lyrics':'Bunny waters a golden seed','story_summary':'Bunny shares golden seeds.',
        'visual_identity':{'characters':'Two toddlers and a lavender bunny.','world':'A peach meadow beside a stream'},
        'scenes':[{'section':'chorus','lyric':'Clap and dance','prompt':'Generic opening'},
                  {'section':'verse','lyric':'Bunny waters a golden seed','visual_action':'Watering the golden seed','prompt':'Bunny in meadow'}]}
  first=episode_thumbnail_prompt(song)
  self.assertIn('Watering the golden seed',first);self.assertIn('lavender bunny',first)
  self.assertNotIn('Five happy toddlers',first);self.assertNotIn('Generic opening',first)
  changed=copy.deepcopy(song);changed['visual_identity']['characters']='Two toddlers and a teal turtle.'
  self.assertNotEqual(first,episode_thumbnail_prompt(changed))

 def test_hook_candidates_skip_repeated_sound_and_keep_valid_new_hook(self):
  from rhyme_writer import fresh_hook_candidates,hook_reason
  repeated={'sound':'trumpa trumpa trumpa toot','action_a':'clap your hands together','action_b':'tap your toes gently'}
  fresh=dict(repeated,sound='pippa pippa patter paws')
  with patch('rhyme_writer.request_json',return_value={'options':[repeated,fresh,repeated,repeated,repeated]}) as ask:
   result=fresh_hook_candidates({'characters':'Baby elephant and toddler'},[{'hook':repeated['sound']}],42)
  self.assertEqual(result[0],fresh['sound']);self.assertEqual(result[0],result[2])
  self.assertIsNone(hook_reason(result,[{'hook':repeated['sound']}]))
  ask.assert_called_once()
