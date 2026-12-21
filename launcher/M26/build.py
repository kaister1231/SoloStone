"""Local release candidate build from reviewed sources and an independently tested session binary."""
from pathlib import Path
import os, re, hashlib, shutil, json, sys, subprocess, argparse, zipfile
from tempfile import TemporaryDirectory
here=Path(__file__).resolve().parent
sha=lambda data: hashlib.sha256(data).hexdigest().upper()
digest=lambda p:sha(p.read_bytes())
def require(ok,msg):
    if not ok:raise ValueError(msg)
def text(p):return p.read_text(encoding='utf-8-sig')
def save(p,s):p.write_text(s,encoding='utf-8-sig')
def build(args):
    require(not args.season_preview or args.check_only,
            'Season preview is limited to local checks, never an installer')
    repo=here.parents[1]
    native=repo/'native'
    session=args.session.resolve(strict=True)
    target=args.output.resolve()
    target.mkdir(parents=True,exist_ok=False)
    app=target/'payload'
    app.mkdir()
    tests=target/'checks'
    tests.mkdir()
    if not args.check_only:
        # Fail before compilation when a release is requested from an unreviewed tree.
        reviewed=subprocess.check_output(['git','-C',repo,'rev-parse','HEAD'],text=True).strip()
        require(reviewed==args.release_commit,'Re-review source snapshot')
        require(not subprocess.check_output(['git','-C',repo,'status','--porcelain']),'uncommitted source')
    # Compilers only see the two reference directories. Runtime admission
    # remains in SoloStonePlayer.cs and the registered adapter.
    managed=args.managed.resolve(strict=True)
    core=args.loader.resolve(strict=True)
    csc=Path(os.environ['WINDIR'])/'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
    def compile(out,src,flags=()):
        subprocess.run([csc,'/nologo','/platform:x64','/optimize+','/langversion:5','/codepage:65001',
            '/out:'+str(out),*flags,*src],check=True,cwd=here)
    def staticpins(pins):return 'internal static class Pins {\n'+''.join(
            '    internal const string '+name+'="'+val+'";\n' for name,val in pins.items())+'}\n'
    pins={
        'Engine':'B3DCA9E34B108D2BFED1E2F0C2C37E621B1D9B032E7CFDD0B63DD738DFDEA214',
        'Host':'F73EC30E4C8396D5195F2AD9A1B0A4948F1EC16E37D57449B140200317E726C5',
        'Fork':'AFC1E55089857594E43622F069419BD0DA544AA5BE3EE65F16454BC57FF6E172',
        'Previous':'87969DF4899BA8A014D323EFB5639AA58B35B69B7FC934EF57B4C00C50718755',
        'Catalog':'7A02D10794CF80C56FA77B1DD235D49B892C8D3E31C2CF56887F696E2CF922A6',
        'Client':'43E877436ACBF2FD6AC14FB4AF13BA63DA0FD4C8BEB07105968048DF2A5CB0CF',
        'Framework':'8255B28902886085C578B9E427D3073C97002DB85176D2090CDEDA90EF14CE70',
        'Managed':'65E8B8E52C0CF9A62DA3C9E649DFD470DBB3B1D64BA9F2FE772245B7E9B60B88'}
    if args.season_preview:
        pins['Engine']='513C91A8B705BA68FA52D4DDC2432064536FC4B109E0096E2E50A16A6062505D'
    require(digest(session)==pins['Engine'],'unverified session for this build')
    require(digest(managed/'Assembly-CSharp.dll')==pins['Managed'] and digest(core/'BepInEx.dll')==pins['Framework'],'managed references changed')
    require(digest(core/'0Harmony.dll')=='1A21CC03424FC82C3DD1346905D16494536B9595AE4162228D99FB7C285C1031','loader mismatch')
    shutil.copyfile(session,app/'TavernSession.exe')
    component=text(repo/'engine/host/ProcessBinding.cs.in')
    pos=component.index('    internal delegate int Record')
    binding=(component[:pos]+text(here/'Portable.cs.in')+'\n'+component[pos:]).replace(
        '__HOST__',pins['Fork']).replace('__HASH__',pins['Engine']).replace('__UPSTREAM__',pins['Catalog'])
    record=text(native/'MatchRecord.cs.in')
    require(record.count('engine="qa",catalog="qa"')==1,'Unexpected match record')
    binding+='\n'+record.replace('engine="qa",catalog="qa"',
        'engine="'+pins['Engine']+'",catalog="'+pins['Catalog']+'"')
    parts='LocalLobby LegacyHost SessionChannel LobbySession UnityDiagnostics TableState Combat PlayerBook Players CustomRules GalleryControl'.split()
    body='\n'.join([text(native/(part+'.cs.in')) for part in parts]+[binding])
    marker='void OnDestroy(){\n        ReleaseLobbyBar(false);'
    require(body.count(marker)==1 and body.count('EngineBinding.MatchesRoot(Paths.GameRootPath)')==1 and 'BepInDependency("solostone.plugin")' in body,'Unexpected registration')
    body=body.replace(marker,'void OnDestroy(){\n        try { EngineBinding.Close(); } catch(Exception e) { Logger.LogWarning(e.GetType().Name); }\n        ReleaseLobbyBar(false);')
    refs=re.findall("'([^']+)'",text(native/'build.ps1').split('$refs = @(',1)[1].split(') |',1)[0])
    require('Assembly-CSharp' in refs and not any('solostone' in n.lower() for n in refs),'Unexpected references')
    libs=[core/'BepInEx.dll',core/'0Harmony.dll']+[managed/(n+'.dll') for n in refs]
    ui=['/r:System.Drawing.dll','/r:System.Windows.Forms.dll','/target:winexe']
    with TemporaryDirectory(dir=target) as scratch:
        d=Path(scratch)
        save(d/'Lobby.cs',body)
        plugin=app/'LocalLobby.dll'
        season_flags=['/define:SEASON15_PREVIEW'] if args.season_preview else []
        compile(plugin,[d/'Lobby.cs'],[*season_flags,'/define:TAVERN_LOCAL_PLAY','/target:library',*('/r:'+str(r) for r in libs)])
        pins['Plugin']=digest(plugin)
        save(d/'Binding.cs','using System;using System.IO;using System.Runtime.InteropServices;\n'+binding)
        save(d/'Pins.cs',staticpins(pins))
        main=[here/name for name in ('Session.cs','SoloStonePlayer.cs','PlayerForm.cs','Slot.cs')]+[d/'Binding.cs']
        flags=[*ui,'/r:System.Web.Extensions.dll',*season_flags]
        compile(app/'TavernPractice.exe',[*main,d/'Pins.cs'],flags)
        if (here/'SlotTests.cs').exists():
            fake={k:v if k in ('Engine','Plugin','Catalog') else sha(k.lower().encode('ascii')) for k,v in pins.items()}
            save(d/'TestPins.cs',staticpins(fake))
            compile(tests/'SlotTests.exe',[*main,d/'TestPins.cs',here/'SlotTests.cs'],
                    ['/r:System.Web.Extensions.dll',*ui[:2],*season_flags,'/define:PACKAGE_TEST','/main:SlotTests'])
            for name in ('TavernSession.exe','LocalLobby.dll'):shutil.copyfile(app/name,tests/name)
        if (here/'Views.cs').exists():
            compile(tests/'Views.exe',[*main,d/'Pins.cs',here/'Setup.cs',here/'Views.cs'],
                    ['/r:System.Web.Extensions.dll',*ui[:2],*season_flags,'/main:Views','/define:PACKAGE_TEST'])
        save(app/'README.txt',text(here/('SeasonPreview.md' if args.season_preview else 'InstallGuide.md')))
        docs=['NOTICE','LICENSE','LICENSE-ADDITIONAL-PERMISSION.md','LICENSES/MIT.txt','LICENSES/CC-BY-4.0.txt','engine/THIRD_PARTY_NOTICES.txt']
        save(app/'Notices.txt','Tavern Practice M26 / Windows x64\nThis local test build uses the historical provider, AutoTavern / TavernGym and the dependencies listed below. The separate host, game and catalog are supplied by the user.\n\n'+'\n\n'.join(text(repo/name) for name in docs))
        subprocess.run([tests/'SlotTests.exe'], cwd=tests, timeout=120, check=True,
                       env=dict(os.environ,TAVERN_TEST_HOME=str(tests)))
        if args.check_only:return
        # The source snapshot already includes the installer and launcher.
        # Archive only the generated binding, pin values and plugin in addition.
        source=app/'Source.zip'
        snapshot=subprocess.check_output(['git','-C',repo,'rev-parse','HEAD'],text=True).strip()
        require(snapshot==args.release_commit,'Re-review source snapshot')
        require(not subprocess.check_output(['git','-C',repo,'status','--porcelain','--untracked-files=no']),'uncommitted source')
        subprocess.run(['git','-C',repo,'archive','--format=zip','--output='+str(source),snapshot],check=True)
        with zipfile.ZipFile(source,'a',zipfile.ZIP_DEFLATED) as z:
            z.write(d/'Lobby.cs','packaging/generated/Lobby.cs')
            z.write(d/'Pins.cs','packaging/generated/Pins.cs')
            z.write(d/'Binding.cs','packaging/generated/Binding.cs')
            for name in z.namelist():
                require(Path(name).suffix.lower() not in ('.exe','.dll','.pdb','.log','.zip','.bak','.jpg','.png','.wav','.mp3','.ogg','.mkv') and Path(name).name.lower()!='cards.json' and not name.startswith('private/'),'unexpected source asset')
    names=['TavernPractice.exe','TavernSession.exe','LocalLobby.dll','Notices.txt','README.txt','Source.zip']
    require(set(f.name for f in app.iterdir())==set(names),'payload not clean')
    resources=['/resource:'+str(app/name)+','+name for name in names]
    installer=target/'TavernPractice-M26.2-Setup-x64.exe'
    compile(installer,[here/'Setup.cs'],[*ui,*resources])
    compile(tests/'TestSetup.exe',[here/'Setup.cs'],[*ui[:2],'/define:PACKAGE_TEST',*resources])
    manifest={f.name:digest(f) for f in [installer,*app.iterdir()]}
    needles=[str(repo),str(here),str(Path.home()),str(managed),str(core),'TAVERN_TEST_HOME','run-guided.py','reference-0626\\observed']
    for path in [installer,app/'TavernPractice.exe',app/'LocalLobby.dll',app/'TavernSession.exe']:
        raw=path.read_bytes().lower()
        for term in needles:
            for value in (term,term.replace('\\','/')):
                require(not any(value.lower().encode(enc) in raw for enc in ('utf8','utf-16le')),'unexpected private build marker in '+path.name)
    (target/'manifest.json').write_text(json.dumps(manifest,indent=2),'utf8')
    print(installer.name,installer.stat().st_size,manifest[installer.name])
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--managed',required=True,type=Path)
    p.add_argument('--loader',required=True,type=Path)
    p.add_argument('--session',required=True,type=Path)
    p.add_argument('--output',required=True,type=Path)
    p.add_argument('--season-preview',action='store_true',help='Local S15 preview with --check-only')
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check-only',action='store_true')
    mode.add_argument('--release-commit',help='Full reviewed Git SHA for a local installer')
    build(p.parse_args())
