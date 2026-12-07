; Inno Setup script for the Windows installer.
;
; Build the application folder first (see web_scraper.spec), then, from the project folder:
;   "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" packaging\web_scraper.iss
;
; Result: dist\WebScraper-Setup.exe. It installs for the current user only, so it does
; not ask for administrator rights, and it adds a Start menu entry and an uninstaller.
; Recipes, run history and exports live in the user's home folder (scrapelab) and are
; left in place when the application is removed.

#define AppName "Web Scraper"
#define AppVersion "0.1.0"
#define AppExe "WebScraper.exe"

[Setup]
AppId={{6F0B3C52-7B1E-4C0A-9E57-2D1C3A6B8E41}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=Web Scraper (educational project)
AppPublisherURL=https://github.com/matinebdi/Web-Scraper
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
SourceDir=..
OutputDir=dist
OutputBaseFilename=WebScraper-Setup
SetupIconFile=packaging\web_scraper.ico
UninstallDisplayIcon={app}\{#AppExe}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "dist\WebScraper\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent
