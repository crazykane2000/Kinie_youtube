import sys, os, shutil, subprocess, threading
from pathlib import Path
from PySide6.QtCore import QObject, Signal, Qt
from PySide6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QComboBox, QFileDialog, QProgressBar, QPlainTextEdit, QMessageBox)

class Events(QObject):
    log = Signal(str)
    progress = Signal(int)
    done = Signal(str, str)

class Studio(QWidget):
    def __init__(self):
        super().__init__(); self.setWindowTitle('Media Extractor Studio'); self.resize(820, 650)
        self.events = Events(); self.events.log.connect(self.add_log); self.events.progress.connect(self.set_progress); self.events.done.connect(self.finished)
        self.busy=False; self.source=None; self.buttons=[]
        layout=QVBoxLayout(self); layout.setContentsMargins(32,26,32,26); layout.setSpacing(12)
        title=QLabel('Media Extractor Studio'); title.setObjectName('title'); layout.addWidget(title)
        layout.addWidget(QLabel('DOWNLOAD  /  EXTRACT  /  SEPARATE'))
        layout.addWidget(QLabel('YouTube URL · authorized content only'))
        self.url=QLineEdit(); self.url.setPlaceholderText('https://www.youtube.com/watch?v=...'); layout.addWidget(self.url)
        row=QHBoxLayout(); self.quality=QComboBox(); self.quality.addItems(['Best available','2160','1440','1080','720','480','360']); self.audio=QComboBox(); self.audio.addItems(['WAV','MP3','FLAC','AAC']); row.addWidget(QLabel('Quality')); row.addWidget(self.quality,1); row.addWidget(QLabel('Audio')); row.addWidget(self.audio,1); layout.addLayout(row)
        self.out=QLineEdit(str(Path.home()/'Downloads'/'Media Extractor')); row=QHBoxLayout(); row.addWidget(self.out,1); self.button(row,'Output folder',self.choose_folder); layout.addLayout(row)
        row=QHBoxLayout(); self.button(row,'Download video',lambda:self.start('download'),True); self.button(row,'Download audio only',lambda:self.start('audio_download')); layout.addLayout(row)
        self.selected=QLabel('No local video selected'); row=QHBoxLayout(); row.addWidget(self.selected,1); self.button(row,'Import media',self.choose_file); layout.addLayout(row)
        row=QHBoxLayout(); self.button(row,'Extract audio',lambda:self.start('audio')); self.button(row,'Silent video',lambda:self.start('silent')); self.button(row,'Separate both',lambda:self.start('both'),True); layout.addLayout(row)
        row=QHBoxLayout(); self.button(row,'AI vocal separation (optional)',lambda:self.start('vocals')); self.button(row,'Open output',self.open_output); layout.addLayout(row)
        self.bar=QProgressBar(); self.bar.setRange(0,100); self.bar.setValue(0); layout.addWidget(self.bar)
        self.log=QPlainTextEdit(); self.log.setReadOnly(True); self.log.setPlaceholderText('Activity and processing details'); layout.addWidget(self.log,1)
        self.setStyleSheet('''QWidget {background:#f7f8fa;color:#182230;font-family:Segoe UI;font-size:14px;} QLabel#title {font-size:30px;font-weight:600;} QLineEdit,QComboBox,QPlainTextEdit {background:white;border:1px solid #d8dde5;border-radius:5px;padding:10px;} QPushButton {background:white;border:1px solid #d8dde5;border-radius:5px;padding:12px;} QPushButton:hover {background:#e9eef8;} QPushButton[primary="true"] {background:#2358d5;color:white;border:0;} QPushButton:disabled {color:#9ca3af;background:#e5e7eb;} QProgressBar {border:0;background:#e0e5ed;border-radius:5px;text-align:center;height:20px;} QProgressBar::chunk {background:#2358d5;border-radius:5px;}''')
    def button(self,row,label,fn,primary=False):
        b=QPushButton(label); b.setProperty('primary',primary); b.clicked.connect(fn); row.addWidget(b); self.buttons.append(b)
    def choose_folder(self):
        p=QFileDialog.getExistingDirectory(self,'Output folder',self.out.text());
        if p:self.out.setText(p)
    def choose_file(self):
        p,_=QFileDialog.getOpenFileName(self,'Select media','','Media (*.mp4 *.mkv *.mov *.webm *.avi *.wav *.mp3 *.m4a *.flac);;All files (*)');
        if p:self.source=Path(p); self.selected.setText(self.source.name)
    def open_output(self):
        try:
            p=Path(self.out.text()).expanduser(); p.mkdir(parents=True,exist_ok=True)
            if sys.platform=='win32':os.startfile(str(p))
            else:subprocess.Popen(['open' if sys.platform=='darwin' else 'xdg-open',str(p)])
        except Exception as e: QMessageBox.warning(self,'Error',str(e))
    def add_log(self,s):self.log.appendPlainText(s)
    def set_progress(self,n):
        if n<0:self.bar.setRange(0,0)
        else:self.bar.setRange(0,100); self.bar.setValue(n)
    def start(self,mode):
        if self.busy:return
        if mode in ('download','audio_download') and not self.url.text().strip():return QMessageBox.warning(self,'URL required','Paste a YouTube URL.')
        if mode not in ('download','audio_download') and not self.source:return QMessageBox.warning(self,'Media required','Import or download a video first.')
        self.busy=True
        for b in self.buttons:b.setEnabled(False)
        self.set_progress(-1); self.add_log('Starting '+mode)
        args=(mode,self.url.text().strip(),Path(self.out.text()).expanduser(),self.quality.currentText(),self.audio.currentText().lower(),self.source)
        threading.Thread(target=self.work,args=args,daemon=True).start()
    def finished(self,error,path):
        self.busy=False
        for b in self.buttons:b.setEnabled(True)
        self.set_progress(0 if error else 100)
        if error:self.add_log(error); QMessageBox.warning(self,'Processing error',error)
        else:
            if path:self.source=Path(path); self.selected.setText(self.source.name)
            self.add_log('Completed. Files saved in output folder.')
    def unique(self,p):
        n=1; q=p
        while q.exists():q=p.with_name(f'{p.stem}_{n}{p.suffix}'); n+=1
        return q
    def ffmpeg(self):
        for p in [Path(sys.executable).parent/'ffmpeg.exe',Path(getattr(sys,'_MEIPASS',Path(__file__).parent))/'ffmpeg.exe']:
            if p.exists():return str(p)
        p=shutil.which('ffmpeg')
        if not p:raise RuntimeError('Install FFmpeg using setup.bat, then reopen the application.')
        return p
    def command(self,args):
        proc=subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,errors='replace',creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if proc.returncode:raise RuntimeError(proc.stderr[-2500:] or proc.stdout[-2500:])
    def work(self,mode,url,out,quality,audio,source):
        try:
            out.mkdir(parents=True,exist_ok=True); ff=self.ffmpeg(); result=''
            if mode in ('download','audio_download'):
                from urllib.parse import urlparse
                from yt_dlp import YoutubeDL
                u=urlparse(url)
                if u.scheme not in ('https','http') or u.hostname not in ('youtube.com','www.youtube.com','m.youtube.com','youtu.be','music.youtube.com'):raise ValueError('Enter a valid YouTube URL.')
                def hook(d):
                    if d['status']=='downloading':
                        total=d.get('total_bytes') or d.get('total_bytes_estimate'); self.events.progress.emit(min(99,int(100*d.get('downloaded_bytes',0)/total)) if total else -1)
                    elif d['status']=='finished':self.events.progress.emit(-1)
                target=out/('download_'+__import__('uuid').uuid4().hex[:8]); target.mkdir()
                opts={'outtmpl':str(target/'%(title).120s [%(id)s].%(ext)s'),'noplaylist':True,'ffmpeg_location':ff,'progress_hooks':[hook],'windowsfilenames':True,'merge_output_format':'mp4'}
                cap='' if quality=='Best available' else f'[height<={quality}]'
                opts['format']='bestaudio/best' if mode=='audio_download' else f'bestvideo{cap}[ext=mp4]+bestaudio[ext=m4a]/best{cap}[ext=mp4]/best{cap}'
                if mode=='audio_download':opts['postprocessors']=[{'key':'FFmpegExtractAudio','preferredcodec':audio,'preferredquality':'320' if audio=='mp3' else '0'}]
                with YoutubeDL(opts) as ydl:ydl.extract_info(url,download=True)
                files=[p for p in target.iterdir() if p.is_file() and p.suffix.lower() in ('.mp4','.mkv','.webm','.mov','.wav','.mp3','.aac','.m4a','.flac')]
                if not files:raise RuntimeError('No completed media file found.')
                result=str(max(files,key=lambda p:p.stat().st_size)) if mode=='download' else ''
                self.events.log.emit(str(target))
            elif mode=='vocals':
                if getattr(sys,'frozen',False):py=shutil.which('python') or shutil.which('py')
                else:py=sys.executable
                if not py:raise RuntimeError('Install Python and Demucs separately for optional AI separation.')
                stemdir=out/'AI stems'; stemdir.mkdir(exist_ok=True)
                self.command([py,'-m','demucs','--two-stems','vocals','-o',str(stemdir),str(source)])
            else:
                if mode in ('audio','both'):
                    dest=self.unique(out/f'{source.stem}_audio.{audio}'); codec={'wav':['-c:a','pcm_s24le','-ar','48000','-ac','2'],'mp3':['-c:a','libmp3lame','-b:a','320k'],'flac':['-c:a','flac'],'aac':['-c:a','aac','-b:a','256k']}[audio]
                    self.command([ff,'-nostdin','-n','-i',str(source),'-map','0:a:0','-vn',*codec,str(dest)]); self.events.log.emit(str(dest))
                if mode in ('silent','both'):
                    dest=self.unique(out/f'{source.stem}_silent.mp4'); base=[ff,'-nostdin','-n','-i',str(source),'-map','0:v:0','-an']
                    try:self.command([*base,'-c:v','copy',str(dest)])
                    except RuntimeError:
                        if dest.exists():dest.unlink()
                        self.command([*base,'-c:v','libx264','-preset','fast','-crf','18','-pix_fmt','yuv420p',str(dest)])
                    self.events.log.emit(str(dest))
            self.events.done.emit('',result)
        except Exception as e:self.events.done.emit(str(e),'')
    def closeEvent(self,event):
        if self.busy:event.ignore(); QMessageBox.information(self,'Processing','Please finish the current operation before closing.')
        else:event.accept()

if __name__=='__main__':
    app=QApplication(sys.argv); w=Studio(); w.show(); sys.exit(app.exec())
