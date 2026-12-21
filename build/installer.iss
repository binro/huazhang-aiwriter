; 大鲸华章 Windows 安装包脚本（Inno Setup 6）
; 版权：大鲸华章

#define MyAppName "大鲸华章"
#define MyAppNameEn "DaJingHuaZhang"
#define MyAppVersion "2.3.2"
#define MyAppPublisher "大鲸华章"
#define MyAppURL "https://shop590395644.taobao.com/"

[Setup]
AppId={{7E3F2C64-9B1D-4A47-8E0A-A1B2C3D4E5F6}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
DefaultDirName={localappdata}\Programs\{#MyAppNameEn}
PrivilegesRequired=lowest
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
OutputDir=installer
OutputBaseFilename=大鲸华章-Setup-{#MyAppVersion}
SetupIconFile=..\src\djwriter\assets\UI\icon.ico
UninstallDisplayIcon={app}\DaJingHuaZhang.exe
Compression=lzma2
SolidCompression=no
WizardStyle=modern
Uninstallable=yes
CreateUninstallRegKey=yes

[Languages]
Name: "chinesesimplified"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"

[Files]
Source: "dist\DaJingHuaZhang\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加任务："

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\DaJingHuaZhang.exe"
Name: "{group}\卸载 {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{userdesktop}\{#MyAppName}"; Filename: "{app}\DaJingHuaZhang.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\DaJingHuaZhang.exe"; Description: "立即启动 {#MyAppName}"; Flags: nowait postinstall skipifsilent

[Messages]
WelcomeLabel2=这将安装 [name/ver] 到您的电脑。%n%n%n%n安装完成后从桌面或开始菜单启动，浏览器将自动打开创作界面。
FinishedLabelNoIcons=大鲸华章已安装到 [dir]。%n%n点击完成即启动（浏览器将自动打开）。

