"""Generate a distinct lyric scene for each five-second slot, with resumable cache."""
import hashlib
import json
import os
import random
from pathlib import Path
from PIL import Image
from image_cpu import MODEL, REVISION


THUMBNAIL_REFERENCE = Path(__file__).resolve().parent/'assets/thumbnail/kids-dance-reference.png'

THUMBNAIL_REFERENCES = (
    THUMBNAIL_REFERENCE,
    THUMBNAIL_REFERENCE.parent/'rose-garden.jpg',
    THUMBNAIL_REFERENCE.parent/'flower-dance.jpg',
    THUMBNAIL_REFERENCE.parent/'animal-costumes.jpg',
    THUMBNAIL_REFERENCE.parent/'rainbow-party.jpg',
    THUMBNAIL_REFERENCE.parent/'dance-stage-clap.png',
    THUMBNAIL_REFERENCE.parent/'dance-stage-wave.png',
    THUMBNAIL_REFERENCE.parent/'dance-stage-bounce.png',
    THUMBNAIL_REFERENCE.parent/'dance-stage-circle.png',
    THUMBNAIL_REFERENCE.parent/'rose-dress-trio.png',
    THUMBNAIL_REFERENCE.parent/'rose-dress-parade.png',
    THUMBNAIL_REFERENCE.parent/'rose-dress-duet.png',
    THUMBNAIL_REFERENCE.parent/'rose-dress-curved-line.png',
    THUMBNAIL_REFERENCE.parent/'flower-dress-pastels.png',
    THUMBNAIL_REFERENCE.parent/'flower-dress-duet.png',
    THUMBNAIL_REFERENCE.parent/'flower-dress-diagonal.png',
    THUMBNAIL_REFERENCE.parent/'flower-dress-friends.png',
    THUMBNAIL_REFERENCE.parent/'fruit-party-four.png',
    THUMBNAIL_REFERENCE.parent/'fruit-party-berry-trio.png',
    THUMBNAIL_REFERENCE.parent/'fruit-party-citrus.png',
    THUMBNAIL_REFERENCE.parent/'fruit-party-rainbow-pair.png',
    THUMBNAIL_REFERENCE.parent/'costume-woodland-friends.png',
    THUMBNAIL_REFERENCE.parent/'costume-duck-and-bunny.png',
    THUMBNAIL_REFERENCE.parent/'costume-five-friends.png',
    THUMBNAIL_REFERENCE.parent/'costume-teddy-pair.png',
)


def thumbnail_reference(identity=''):
    override = os.getenv('THUMBNAIL_REFERENCE_IMAGE')
    # Stable pseudo-random selection: shards and retries of the same generation agree.
    selection_seed = os.getenv('SONG_RUN_ID', '') + ':' + identity
    path = Path(override) if override else random.Random(selection_seed).choice(THUMBNAIL_REFERENCES)
    if not path.is_absolute():
        path = Path(__file__).resolve().parent/path
    strength = float(os.getenv('THUMBNAIL_DENOISE_STRENGTH', '0.50'))
    if not 0 < strength <= 1:
        raise ValueError('Thumbnail strength must be greater than zero and at most one')
    with Image.open(path) as image:
        image.verify()
    root = Path(__file__).resolve().parent
    return dict(reference_image=str(path.relative_to(root)) if path.is_relative_to(root) else str(path),
                reference_sha256=hashlib.sha256(path.read_bytes()).hexdigest(), strength=strength)


def episode_thumbnail_prompt(song):
    """Compose a new hero moment from the AI-written episode, not a stock cast."""
    cast=song.get('visual_identity',{}).get('characters','')
    world=song.get('visual_identity',{}).get('world','')
    verses=[scene for scene in song['scenes'] if scene.get('section')=='verse'] or song['scenes']
    index=int(hashlib.sha256(song.get('lyrics','').encode()).hexdigest()[:8],16)%len(verses)
    scene=verses[index]
    action=scene.get('visual_action') or scene.get('lyric') or scene['prompt']
    return ('Cute colorful 3D storybook cartoon, rounded nursery rhyme animation. '
        +cast+' '+action+'. '+world+'. '+song.get('story_summary','')+'. '
        'One clear expressive story moment, large joyful faces and one relevant story prop. '
        'Keep the exact episode cast and its clothing, animal colors and setting. '
        'Bright clean color contrast, uncluttered background, visible hands and feet. '
        'Use the reference for rendering style only, not its cast or props. '
        'No extra children, unrelated animals, writing, logos or photography.')


def image_plan(song):
    from kids_rhymes import validate_storyboard
    validate_storyboard(song)
    identity = hashlib.sha256(json.dumps(song, sort_keys=True).encode()).hexdigest()
    portrait = os.getenv('IMAGE_VARIANT') == 'portrait'
    scenes = song['scenes']
    if portrait:
        from shorts import validate_clip
        start, seconds = int(os.getenv('CLIP_START', '0')), int(os.getenv('CLIP_SECONDS', '40'))
        validate_clip(start, seconds)
        if start + seconds > song['duration']:
            raise ValueError('Portrait clip exceeds song duration')
        scenes = scenes[start//5:(start+seconds)//5]
        identity += '-portrait-v2'
    entries = [(f"scene-{s['index']:03d}", s['prompt']) for s in scenes]
    if portrait:
        entries = [(kind, 'Portrait 9:16 composition, full-height storybook scene. ' +
                    prompt.replace('wide landscape', 'vertical composition') +
                    ' Keep characters and lyric props visible, no borders or panels.')
                   for kind, prompt in entries]
    else:
        entries.append(('thumbnail',episode_thumbnail_prompt(song)))
    plans = [dict(kind=kind, prompt=prompt, seed=int(hashlib.sha256((identity+kind).encode()).hexdigest()[:8],16),
        model=MODEL, revision=REVISION, width=int(os.getenv('CPU_IMAGE_WIDTH','576' if portrait else '1024')),
        height=int(os.getenv('CPU_IMAGE_HEIGHT','1024' if portrait else '576')), steps=int(os.getenv('CPU_IMAGE_STEPS','16')),
        visual_style='dudi-storybook-v2', allow_text=False) for kind,prompt in entries]
    if not portrait:
        thumbnail=plans[-1]
        thumbnail.update(width=int(os.getenv('THUMBNAIL_IMAGE_WIDTH','1344')),
                         height=int(os.getenv('THUMBNAIL_IMAGE_HEIGHT','768')),
                         steps=int(os.getenv('THUMBNAIL_IMAGE_STEPS','20')),
                         visual_style='dudi-episode-storybook-hd-v2', **thumbnail_reference(identity))
        w,h,steps=thumbnail['width'],thumbnail['height'],thumbnail['steps']
        if (w%8 or h%8 or not 256<=w<=1536 or not 256<=h<=1536
                or abs(w/h-16/9)>.1 or not 1<=steps<=50):
            raise ValueError('Thumbnail requires near-16:9 dimensions, multiples of eight in 256–1536 and 1–50 steps')
    return plans


def generate_song_images(root, song):
    from image_cpu import generate
    root = Path(root)
    if os.getenv('IMAGE_VARIANT') == 'portrait':
        root = root/'portrait'
    root.mkdir(parents=True, exist_ok=True)
    shard, count = int(os.getenv('IMAGE_SHARD','0')), int(os.getenv('IMAGE_SHARDS','1'))
    if not 0 <= shard < count:
        raise ValueError('Invalid image shard')
    manifest = root/f'image-manifest-{shard:02d}.json'
    previous = json.loads(manifest.read_text()) if manifest.exists() else {}
    completed = {}
    for i, plan in enumerate(image_plan(song)):
        if i % count != shard:
            continue
        kind = plan['kind']
        target = root/f'{kind}-source.png'
        valid = False
        if previous.get(kind) == plan and target.exists():
            try:
                with Image.open(target) as im:
                    im.verify()
                valid = True
            except (OSError,ValueError):
                pass
        if not valid:
            temporary = target.with_suffix('.tmp.png')
            reference_options = {}
            if 'reference_image' in plan:
                reference = Path(plan['reference_image'])
                if not reference.is_absolute():
                    reference = Path(__file__).resolve().parent/reference
                reference_options = dict(reference_image=reference, strength=plan['strength'])
            generate(plan['prompt'], temporary, seed=plan['seed'], allow_text=False,
                     width=plan['width'], height=plan['height'], steps=plan['steps'], **reference_options)
            with Image.open(temporary) as im:
                im.verify()
            temporary.replace(target)
        completed[kind] = plan
        temp = manifest.with_suffix('.tmp')
        temp.write_text(json.dumps(completed,indent=2))
        temp.replace(manifest)
    return completed
