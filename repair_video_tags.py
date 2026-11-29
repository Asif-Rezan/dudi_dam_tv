"""Validate or regenerate saved tags before entering the upload-only stage."""
import argparse
import json
from pathlib import Path
import re
from upload_metadata import ensure_ai_tags, song_tags


def repair(run_id, check=False):
    if not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}', run_id):
        raise ValueError('Invalid run ID')
    path = Path('output') / run_id / 'song.json'
    song = json.loads(path.read_text())
    try:
        song_tags(song)
        return True
    except ValueError:
        if check:
            return False
    from motion_video import render_is_current, render_identity
    was_current = render_is_current(path.parent)
    ensure_ai_tags(song)
    temporary = path.with_suffix('.tags.tmp')
    temporary.write_text(json.dumps(song, ensure_ascii=False, indent=2))
    temporary.replace(path)
    if was_current:
        # Only tags/provenance changed; preserve a previously verified render.
        manifest = path.parent / 'render-state.json'
        temporary = manifest.with_suffix('.tags.tmp')
        temporary.write_text(json.dumps(render_identity(path.parent)))
        temporary.replace(manifest)
    return True


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--run-id', required=True)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    raise SystemExit(0 if repair(args.run_id, args.check) else 1)
