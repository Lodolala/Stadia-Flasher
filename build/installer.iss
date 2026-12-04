; Stadia 刷机助手 —— 标准 Windows 安装包（Inno Setup 6）
; 便携版直接用 dist\StadiaFlasher.exe；本脚本生成带开始菜单、桌面快捷方式和卸载入口的安装包。
; 编译：iscc installer.iss
; 输出：installer-output\StadiaFlasher-setup-v1.0.2.exe

#define MyAppName "Stadia 刷机助手"
#define MyAppVersion "1.0.2"
#define MyAppPublisher "YUYEYU1412"
#define MyAppURL "https://github.com/YUYEYU1412/Stadia-Xbox-Firmware"
#define MyAppExeName "StadiaFlasher.exe"

[Setup]
AppId={{8E6A1C74-5B92-4A6E-9F3D-2C1B7A9E4D10}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}
DefaultDirName={autopf}\StadiaFlasher
DefaultGroupName={#MyAppName}
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName} {#MyAppVersion}
OutputDir=installer-output
OutputBaseFilename=StadiaFlasher-setup-v{#MyAppVersion}
SetupIconFile=app-icon.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
LicenseFile=..\Stadia-Xbox-Firmware\NOTICE.md

[Languages]
Name: "chinesesimplified"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加任务:"; Flags: unchecked

[Files]
; 单文件便携 exe：内置前端、5 个固件、flashloader、payload、Zadig 2.9，无外部资源需要随包携带
Source: "dist\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\卸载 {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "立即运行 {#MyAppName}"; Flags: nowait postinstall skipifsilent
