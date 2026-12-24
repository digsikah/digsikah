; SPDX-FileCopyrightText: 2026 Digsikah Contributors
; SPDX-License-Identifier: GPL-3.0-or-later
;
; Digsikah's installer for Windows, made with Inno Setup 6.6
; or later (CreateCustomForm takes its size since 6.6).
;
; Build it after freezing the program (setup.py build_exe):
;   iscc /DAppVersion=0.1.0b1 /DArch=x86_64 build-aux\windows\digsikah.iss
;
; Uninstalling asks whether to also delete your data, unchecked: if you don't check it,
; everything stays and you can reinstall without losing anything. Your music is never
; touched: finished downloads and shared folders stay where they are.

#ifndef AppVersion
  #define AppVersion "0.1.0b1"
#endif
#ifndef Arch
  #define Arch "x86_64"
#endif

#define AppName "Digsikah"
#define AppExe "Digsikah.exe"
#define SourceDir "build\package\Digsikah"

[Setup]
; Digsikah's own identity: never the one of Nicotine+, so both can live together
AppId={{B7E2C6A4-3F1D-4E8B-9A57-6C2D1E0F4A93}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=Digsikah Contributors
AppPublisherURL=https://github.com/digsikah/digsikah
AppSupportURL=https://github.com/digsikah/digsikah/issues
AppUpdatesURL=https://github.com/digsikah/digsikah/releases
AppCopyright=© 2026 Digsikah Contributors, © 2004–2026 Nicotine+ Contributors
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=admin
PrivilegesRequiredOverridesAllowed=dialog
LicenseFile=..\..\COPYING
OutputDir=build
OutputBaseFilename={#AppName}-{#AppVersion}-{#Arch}-setup
SetupIconFile=digsikah.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
WizardStyle=modern
Compression=lzma2
SolidCompression=yes
CloseApplications=yes
; Digsikah holds this while it runs (pynicotine/gtkgui/__init__.py). Closing its window only sends it
; to the tray, so installing and removing first ask to quit it: otherwise files stay in use
AppMutex=DigsikahRunning
#if Arch == "arm64"
ArchitecturesAllowed=arm64
ArchitecturesInstallIn64BitMode=arm64
#else
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
#endif

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "catalan"; MessagesFile: "compiler:Languages\Catalan.isl"
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "french"; MessagesFile: "compiler:Languages\French.isl"
Name: "german"; MessagesFile: "compiler:Languages\German.isl"
Name: "italian"; MessagesFile: "compiler:Languages\Italian.isl"

[Messages]
english.SetupAppRunningError=Digsikah is open. It may be next to the clock, even if you don't see its window.%n%nRight-click its icon and choose "Quit Digsikah". Then click OK.
english.UninstallAppRunningError=Digsikah is open. It may be next to the clock, even if you don't see its window.%n%nRight-click its icon and choose "Quit Digsikah". Then click OK.
catalan.SetupAppRunningError=Digsikah és obert. Potser és al costat del rellotge, encara que no en vegis la finestra.%n%nFes clic dret a la icona i tria «Surt de Digsikah». Després, torna aquí i accepta.
catalan.UninstallAppRunningError=Digsikah és obert. Potser és al costat del rellotge, encara que no en vegis la finestra.%n%nFes clic dret a la icona i tria «Surt de Digsikah». Després, torna aquí i accepta.
spanish.SetupAppRunningError=Digsikah está abierto. Puede estar junto al reloj, aunque no veas su ventana.%n%nHaz clic derecho en su icono y elige «Salir de Digsikah». Después, pulsa Aceptar.
spanish.UninstallAppRunningError=Digsikah está abierto. Puede estar junto al reloj, aunque no veas su ventana.%n%nHaz clic derecho en su icono y elige «Salir de Digsikah». Después, pulsa Aceptar.
french.SetupAppRunningError=Digsikah est ouvert. Il est peut-être à côté de l'horloge, même si vous ne voyez pas sa fenêtre.%n%nFaites un clic droit sur son icône et choisissez « Quitter Digsikah ». Cliquez ensuite sur OK.
french.UninstallAppRunningError=Digsikah est ouvert. Il est peut-être à côté de l'horloge, même si vous ne voyez pas sa fenêtre.%n%nFaites un clic droit sur son icône et choisissez « Quitter Digsikah ». Cliquez ensuite sur OK.
german.SetupAppRunningError=Digsikah ist geöffnet. Vielleicht ist es neben der Uhr, auch wenn du sein Fenster nicht siehst.%n%nKlicke mit der rechten Maustaste auf das Symbol und wähle „Digsikah beenden“. Klicke danach auf OK.
german.UninstallAppRunningError=Digsikah ist geöffnet. Vielleicht ist es neben der Uhr, auch wenn du sein Fenster nicht siehst.%n%nKlicke mit der rechten Maustaste auf das Symbol und wähle „Digsikah beenden“. Klicke danach auf OK.
italian.SetupAppRunningError=Digsikah è aperto. Potrebbe essere accanto all'orologio, anche se non vedi la sua finestra.%n%nFai clic con il tasto destro sulla sua icona e scegli «Esci da Digsikah». Poi fai clic su OK.
italian.UninstallAppRunningError=Digsikah è aperto. Potrebbe essere accanto all'orologio, anche se non vedi la sua finestra.%n%nFai clic con il tasto destro sulla sua icona e scegli «Esci da Digsikah». Poi fai clic su OK.

[CustomMessages]
english.SlskLinks=Open slsk:// links with Digsikah
english.RemoveTitle=Remove Digsikah
english.RemoveQuestion=Do you want to remove Digsikah from this computer?
english.DeleteData=Also delete my data
english.KeepText=Your settings, groups, permissions, wishes and history stay on this computer. If you install Digsikah again, everything will be there.
english.DeleteText=Your settings, database, backups, logs and half-downloaded files will be deleted. It can't be undone. Your Soulseek account isn't deleted.
english.MusicText=Your music is never touched: finished downloads and the folders you share stay where they are.
english.RemoveButton=Remove
english.CancelButton=Cancel
english.DataKept=Digsikah has been removed. Your data stayed in:
english.DataDeleted=Digsikah and your data have been removed.

catalan.SlskLinks=Obre els enllaços slsk:// amb Digsikah
catalan.RemoveTitle=Treu Digsikah
catalan.RemoveQuestion=Vols treure Digsikah d'aquest ordinador?
catalan.DeleteData=Esborra també les meves dades
catalan.KeepText=La configuració, els grups, els permisos, els desitjos i l'historial es queden en aquest ordinador. Si tornes a instal·lar Digsikah, ho tindràs tot.
catalan.DeleteText=S'esborraran la configuració, la base de dades, les còpies de seguretat, els registres i els fitxers a mig baixar. No es pot desfer. El teu compte de Soulseek no s'esborra.
catalan.MusicText=La teva música no es toca mai: les baixades acabades i les carpetes que comparteixes es queden on són.
catalan.RemoveButton=Treu-lo
catalan.CancelButton=Cancel·la
catalan.DataKept=Digsikah s'ha tret. Les teves dades s'han quedat a:
catalan.DataDeleted=S'han tret Digsikah i les teves dades.

spanish.SlskLinks=Abrir los enlaces slsk:// con Digsikah
spanish.RemoveTitle=Quitar Digsikah
spanish.RemoveQuestion=¿Quieres quitar Digsikah de este equipo?
spanish.DeleteData=Borrar también mis datos
spanish.KeepText=La configuración, los grupos, los permisos, los deseos y el historial se quedan en este equipo. Si vuelves a instalar Digsikah, lo tendrás todo.
spanish.DeleteText=Se borrarán la configuración, la base de datos, las copias de seguridad, los registros y los archivos a medio descargar. No se puede deshacer. Tu cuenta de Soulseek no se borra.
spanish.MusicText=Tu música no se toca nunca: las descargas terminadas y las carpetas que compartes se quedan donde están.
spanish.RemoveButton=Quitar
spanish.CancelButton=Cancelar
spanish.DataKept=Digsikah se ha quitado. Tus datos se han quedado en:
spanish.DataDeleted=Se han quitado Digsikah y tus datos.

french.SlskLinks=Ouvrir les liens slsk:// avec Digsikah
french.RemoveTitle=Supprimer Digsikah
french.RemoveQuestion=Voulez-vous supprimer Digsikah de cet ordinateur ?
french.DeleteData=Supprimer aussi mes données
french.KeepText=Vos réglages, groupes, autorisations, souhaits et votre historique restent sur cet ordinateur. Si vous réinstallez Digsikah, vous retrouverez tout.
french.DeleteText=Vos réglages, la base de données, les sauvegardes, les journaux et les fichiers à moitié téléchargés seront supprimés. C'est irréversible. Votre compte Soulseek n'est pas supprimé.
french.MusicText=Votre musique n'est jamais touchée : les téléchargements terminés et les dossiers que vous partagez restent où ils sont.
french.RemoveButton=Supprimer
french.CancelButton=Annuler
french.DataKept=Digsikah a été supprimé. Vos données sont restées dans :
french.DataDeleted=Digsikah et vos données ont été supprimés.

german.SlskLinks=slsk://-Links mit Digsikah öffnen
german.RemoveTitle=Digsikah entfernen
german.RemoveQuestion=Möchtest du Digsikah von diesem Computer entfernen?
german.DeleteData=Auch meine Daten löschen
german.KeepText=Deine Einstellungen, Gruppen, Berechtigungen, Wünsche und dein Verlauf bleiben auf diesem Computer. Wenn du Digsikah wieder installierst, ist alles noch da.
german.DeleteText=Deine Einstellungen, die Datenbank, Sicherungen, Protokolle und halb heruntergeladene Dateien werden gelöscht. Das lässt sich nicht rückgängig machen. Dein Soulseek-Konto wird nicht gelöscht.
german.MusicText=Deine Musik wird nie angerührt: Fertige Downloads und die Ordner, die du teilst, bleiben, wo sie sind.
german.RemoveButton=Entfernen
german.CancelButton=Abbrechen
german.DataKept=Digsikah wurde entfernt. Deine Daten sind noch hier:
german.DataDeleted=Digsikah und deine Daten wurden entfernt.

italian.SlskLinks=Apri i link slsk:// con Digsikah
italian.RemoveTitle=Rimuovi Digsikah
italian.RemoveQuestion=Vuoi rimuovere Digsikah da questo computer?
italian.DeleteData=Elimina anche i miei dati
italian.KeepText=Le impostazioni, i gruppi, i permessi, i desideri e la cronologia restano su questo computer. Se installi di nuovo Digsikah, ritroverai tutto.
italian.DeleteText=Le impostazioni, il database, i backup, i registri e i file scaricati a metà verranno eliminati. Non si può annullare. Il tuo account Soulseek non viene eliminato.
italian.MusicText=La tua musica non viene mai toccata: i download completati e le cartelle che condividi restano dove sono.
italian.RemoveButton=Rimuovi
italian.CancelButton=Annulla
italian.DataKept=Digsikah è stato rimosso. I tuoi dati sono rimasti in:
italian.DataDeleted=Digsikah e i tuoi dati sono stati rimossi.

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "slsklinks"; Description: "{cm:SlskLinks}"

; An update replaces the program whole: a library that the new version no longer has can't stay behind.
; Nothing of the user's lives here, it's all in the data folder
[InstallDelete]
Type: filesandordirs; Name: "{app}\lib"
Type: filesandordirs; Name: "{app}\share"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

; Removed in RemoveFromWindows, and only if they still open this Digsikah
[Registry]
Root: HKA; Subkey: "Software\Classes\slsk"; ValueType: string; ValueName: ""; ValueData: "URL:Soulseek Protocol"; Tasks: slsklinks
Root: HKA; Subkey: "Software\Classes\slsk"; ValueType: string; ValueName: "URL Protocol"; ValueData: ""; Tasks: slsklinks
Root: HKA; Subkey: "Software\Classes\slsk\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#AppExe}"" ""%1"""; Tasks: slsklinks

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

[Code]
var
  DeleteData, Asked: Boolean;
  DataCheck: TNewCheckBox;
  ExplanationLabel: TNewStaticText;

function DataFolder(): String;
begin
  Result := ExpandConstant('{userappdata}\Digsikah');
end;

function DocumentsFolder(): String;
begin
  { Where the program makes it, which is not the Documents of Windows when OneDrive keeps the documents }
  Result := GetEnv('USERPROFILE') + '\Documents\Digsikah';
end;

function DownloadFolder(): String;
var
  Contents: AnsiString;
  Text: String;
  Position: Integer;
begin
  { The one chosen in Digsikah, read from its settings }
  Result := GetEnv('USERPROFILE') + '\Downloads\Digsikah';

  if not LoadStringFromFile(DataFolder() + '\config\config', Contents) then
    exit;

  Text := #10 + UTF8Decode(Contents);
  Position := Pos(#10 + 'downloaddir = ', Text);

  if Position = 0 then
    exit;

  Delete(Text, 1, Position + Length('downloaddir = '));
  Position := Pos(#10, Text);

  if Position > 0 then
    Text := Copy(Text, 1, Position - 1);

  Text := Trim(Text);
  StringChangeEx(Text, '/', '\', True);
  StringChangeEx(Text, '${NICOTINE_DATA_HOME}', DataFolder(), True);

  if (Copy(Text, 2, 2) = ':\') or (Copy(Text, 1, 2) = '\\') then
    Result := RemoveBackslashUnlessRoot(Text);
end;

procedure RemoveFromWindows();
var
  Command, RunKey: String;
begin
  { The slsk:// links, unless another program (Nicotine+) has taken them since }
  if RegQueryStringValue(HKA, 'Software\Classes\slsk\shell\open\command', '', Command) and
      (Pos(Lowercase(ExpandConstant('{app}\{#AppExe}')), Lowercase(Command)) > 0) then
    RegDeleteKeyIncludingSubkeys(HKA, 'Software\Classes\slsk');

  { Start with Windows, unless it opens another copy (the portable version) }
  RunKey := 'Software\Microsoft\Windows\CurrentVersion\Run';

  if RegQueryStringValue(HKCU, RunKey, 'Digsikah', Command) and
      (Pos(Lowercase(ExpandConstant('{app}\{#AppExe}')), Lowercase(Command)) > 0) then
  begin
    RegDeleteValue(HKCU, RunKey, 'Digsikah');
    RegDeleteValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run', 'Digsikah');
  end;
end;

procedure UpdateExplanation(Sender: TObject);
begin
  if DataCheck.Checked then
    ExplanationLabel.Caption := CustomMessage('DeleteText')
  else
    ExplanationLabel.Caption := CustomMessage('KeepText');
end;

function AskHowToRemove(): Boolean;
var
  Form: TSetupForm;
  QuestionLabel, MusicLabel: TNewStaticText;
  RemoveButton, CancelButton: TNewButton;
  Margin, Width: Integer;
begin
  Form := CreateCustomForm(ScaleX(460), ScaleY(250), False, False);

  try
    Form.Caption := CustomMessage('RemoveTitle');
    Margin := ScaleX(16);
    Width := Form.ClientWidth - 2 * Margin;

    QuestionLabel := TNewStaticText.Create(Form);
    QuestionLabel.Parent := Form;
    QuestionLabel.Left := Margin;
    QuestionLabel.Top := ScaleY(16);
    QuestionLabel.Width := Width;
    QuestionLabel.WordWrap := True;
    QuestionLabel.Font.Style := [fsBold];
    QuestionLabel.Caption := CustomMessage('RemoveQuestion');

    DataCheck := TNewCheckBox.Create(Form);
    DataCheck.Parent := Form;
    DataCheck.Left := Margin;
    DataCheck.Top := ScaleY(48);
    DataCheck.Width := Width;
    DataCheck.Caption := CustomMessage('DeleteData');
    DataCheck.Checked := False;
    DataCheck.OnClick := @UpdateExplanation;

    ExplanationLabel := TNewStaticText.Create(Form);
    ExplanationLabel.Parent := Form;
    ExplanationLabel.Left := Margin;
    ExplanationLabel.Top := ScaleY(76);
    ExplanationLabel.Width := Width;
    ExplanationLabel.Height := ScaleY(60);
    ExplanationLabel.AutoSize := False;
    ExplanationLabel.WordWrap := True;
    UpdateExplanation(nil);

    MusicLabel := TNewStaticText.Create(Form);
    MusicLabel.Parent := Form;
    MusicLabel.Left := Margin;
    MusicLabel.Top := ScaleY(144);
    MusicLabel.Width := Width;
    MusicLabel.Height := ScaleY(40);
    MusicLabel.AutoSize := False;
    MusicLabel.WordWrap := True;
    MusicLabel.Caption := CustomMessage('MusicText');

    CancelButton := TNewButton.Create(Form);
    CancelButton.Parent := Form;
    CancelButton.Width := ScaleX(96);
    CancelButton.Height := ScaleY(28);
    CancelButton.Left := Form.ClientWidth - Margin - CancelButton.Width;
    CancelButton.Top := Form.ClientHeight - ScaleY(44);
    CancelButton.Caption := CustomMessage('CancelButton');
    CancelButton.ModalResult := mrCancel;
    CancelButton.Cancel := True;

    RemoveButton := TNewButton.Create(Form);
    RemoveButton.Parent := Form;
    RemoveButton.Width := ScaleX(96);
    RemoveButton.Height := ScaleY(28);
    RemoveButton.Left := CancelButton.Left - ScaleX(8) - RemoveButton.Width;
    RemoveButton.Top := CancelButton.Top;
    RemoveButton.Caption := CustomMessage('RemoveButton');
    RemoveButton.ModalResult := mrOk;
    RemoveButton.Default := True;

    Result := (Form.ShowModal() = mrOk);
    DeleteData := Result and DataCheck.Checked;
  finally
    Form.Free();
  end;
end;

function InitializeUninstall(): Boolean;
var
  Parameters: String;
  ResultCode: Integer;
begin
  Asked := ExpandConstant('{param:ASKED|0}') = '1';
  DeleteData := Asked and (ExpandConstant('{param:DELETEDATA|0}') = '1');
  Result := UninstallSilent();

  if Result or not AskHowToRemove() then
    exit;

  { Inno Setup would now ask again, with its own words: "and all of its components", which isn't what was
    chosen if the data stays. Already asked, it goes on by itself, showing only the progress }
  Parameters := '/SILENT /ASKED=1';

  if DeleteData then
    Parameters := Parameters + ' /DELETEDATA=1';

  if not Exec(ExpandConstant('{uninstallexe}'), Parameters, '', SW_SHOWNORMAL, ewNoWait, ResultCode) then
    { It couldn't start: Inno Setup's own question, then }
    Result := True;

  Asked := Result;
end;

procedure DeleteDataItems();
var
  Folder: String;
begin
  { Only what Digsikah itself keeps. Music folders are never in this list: by default
    downloads go to Downloads\Digsikah, outside the data folder. If someone chose
    a download folder inside the data folder, it stays: only known items are deleted. }

  { Half-downloaded files wait in a folder of their own, inside the one for downloads }
  DelTree(DownloadFolder() + '\.incomplete', True, True, True);

  Folder := DataFolder();
  DelTree(Folder + '\config', True, True, True);
  DelTree(Folder + '\logs', True, True, True);
  DelTree(Folder + '\errorlogs', True, True, True);
  DelTree(Folder + '\incomplete', True, True, True);
  DelTree(Folder + '\backups', True, True, True);
  DelTree(Folder + '\usershares', True, True, True);
  DelTree(Folder + '\browse-cache', True, True, True);
  DelTree(Folder + '\plugins', True, True, True);
  DelTree(Folder + '\addons', True, True, True);
  DelTree(Folder + '\.nicotine-icon-theme', True, True, True);
  DelTree(Folder + '\profile-picture.*', False, True, False);
  DelTree(Folder + '\*.db', False, True, False);
  DelTree(Folder + '\*.db-*', False, True, False);
  DelTree(Folder + '\*.dbn', False, True, False);
  DelTree(Folder + '\*.json', False, True, False);
  DelTree(Folder + '\*.old', False, True, False);
  RemoveDir(Folder);

  Folder := DocumentsFolder();
  { Its name is in the language Digsikah had (test_i18n checks that they're all here) }
  DelTree(Folder + '\Backups', True, True, True);
  DelTree(Folder + '\Còpies de seguretat', True, True, True);
  DelTree(Folder + '\Copias de seguridad', True, True, True);
  DelTree(Folder + '\Sauvegardes', True, True, True);
  DelTree(Folder + '\Sicherungen', True, True, True);
  DelTree(Folder + '\Backup', True, True, True);
  DelTree(Folder + '\Babeskopiak', True, True, True);
  RemoveDir(Folder);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
    RemoveFromWindows();

  if CurUninstallStep <> usPostUninstall then
    exit;

  if DeleteData then
  begin
    DeleteDataItems();

    if Asked then
      MsgBox(CustomMessage('DataDeleted'), mbInformation, MB_OK);
  end
  else if Asked and DirExists(DataFolder()) then
    MsgBox(CustomMessage('DataKept') + #13#10 + DataFolder(), mbInformation, MB_OK);
end;
