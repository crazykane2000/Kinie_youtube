from PyInstaller.utils.hooks import collect_all

data, binaries, hidden_imports = collect_all('yt_dlp')
data.append(('assets/kinie-yt.png', 'assets'))
data.append(('assets/samples', 'assets/samples'))
analysis = Analysis(
    ['app.py'], binaries=binaries, datas=data, hiddenimports=hidden_imports,
    noarchive=False,
)
archive = PYZ(analysis.pure)
executable = EXE(
    archive, analysis.scripts, [], exclude_binaries=True,
    name='CatpopsMediaStudio', console=False, upx=False,
    icon='assets/kinie-yt.ico',
)
distribution = COLLECT(
    executable, analysis.binaries, analysis.datas,
    name='CatpopsMediaStudio', upx=False,
)
