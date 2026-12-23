import pathlib
root = pathlib.Path(__file__).resolve().parents[1]
game = root / 'starter-games'
assert {p.name for p in game.iterdir()} == {'star-dash'}
assert (game/'star-dash/game.js').is_file()
workflow = (root/'.github/workflows/build-alpha.yml').read_bytes()
assert workflow == (root/'image-builder/build-alpha.workflow.yml').read_bytes()
assert b'github.event.repository.private' not in workflow
assert b'contents: write' not in workflow
print('Distribution checks passed')
