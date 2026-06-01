[Setup]
AppName=Video Assistant
AppVersion=1.0
AppPublisher=VideoAssistant
DefaultDirName={autopf}\VideoAssistant
DefaultGroupName=Video Assistant
OutputBaseFilename=VideoAssistantSetup
Compression=lzma2
SolidCompression=yes
PrivilegesRequired=lowest

[Files]
Source: "dist\VideoAssistant\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Video Assistant"; Filename: "{app}\VideoAssistant.exe"
Name: "{commondesktop}\Video Assistant"; Filename: "{app}\VideoAssistant.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Additional icons:"

[Run]
Filename: "{app}\VideoAssistant.exe"; Description: "Launch Video Assistant"; Flags: nowait postinstall skipifsilent
