import pathlib,runpy,tempfile
prepare=runpy.run_path(str(pathlib.Path(__file__).resolve().parents[1]/'tools/prepare-game.py'))['prepare']
with tempfile.TemporaryDirectory() as t:
    root=pathlib.Path(t);src=root/'src';src.mkdir();out=root/'out'
    (src/'index.html').write_text('<html><!-- ARCADE_ADAPTER --><script src="game.js"></script></html>')
    (src/'game.js').write_text('// reviewed example')
    prepare(src,out)
    assert 'arcade-bridge.js' in (out/'index.html').read_text()
    assert (out/'arcade-integrity.json').is_file()
    (src/'bad').symlink_to('/etc/passwd')
    try:prepare(src,root/'bad')
    except ValueError:pass
    else:raise AssertionError('symlink accepted')
print('Reviewed game staging tests passed')
