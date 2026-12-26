; The page with the whole privacy policy, included by ritmelli.iss: after the license of the voices,
; and only for reading. The text is the one of PRIVACIDADE.md, without the Markdown and with each
; web link as its address: choices_test.py compares the two. The e-mail of the contact stays only in
; PRIVACIDADE.md, and the page links to it. In silence, as the update task runs the setup, the page
; is not even made, so nothing wrong in it can stop an update.

; the sections of the page, in order: <name>Title and <name>Text of [CustomMessages]. In a text, %n
; starts a paragraph, and "%n- " an item of a list
#define PolicySections "Internet;UsageData;Sessions;Controller"

[CustomMessages]
pt.PrivacyTitle=Política de privacidade
en.PrivacyTitle=Privacy Policy
pt.PrivacyDescription=Veja quando o Ritmelli acessa a internet e o que ele faz com os seus dados.
en.PrivacyDescription=See when Ritmelli connects to the internet and what it does with your data.
pt.InternetTitle=Política de privacidade do Ritmelli
pt.InternetText=O Ritmelli é executado no seu computador, e o seu celular se comunica diretamente com ele na sua rede \
  local. O Ritmelli e o seu instalador acessam a internet nas seguintes situações: \
  %n- YouTube e YouTube Music: quando você busca, ouve, baixa ou pede músicas parecidas (e, para links colados de \
  outros sites, o site do link); quando ele busca a faixa de álbum no YouTube Music para clipes da fila automática e \
  para as capas dos discos da prateleira (pelo título, com o nome do canal na frente quando o título não o traz, \
  exceto em envios comuns), carregando as capas dos servidores de imagens do YouTube e do YouTube Music; ao preparar a \
  conexão com o YouTube (youtube.com/robots.txt) e ao abrir um vídeo público do YouTube em uma instância temporária e \
  sem janela do Microsoft Edge para obter um identificador de visitante para a reprodução e para uma nova tentativa \
  quando o YouTube recusa um download; e quando você escolhe Abrir no YouTube na prateleira. O YouTube e o YouTube \
  Music são serviços do Google, sujeitos à política de privacidade do Google \
  (https://policies.google.com/privacy?hl=pt-BR). \
  %n- Atualizações no GitHub: a tarefa de atualização consulta no ritmelli-releases \
  (https://github.com/ritmelli/ritmelli-releases) o manifesto público das versões e a assinatura dele e, se houver uma \
  versão nova, baixa o instalador listado no manifesto, sem enviar nenhum dado seu. \
  %n- Vozes do pedal de troca de voz no GitHub: o instalador baixa do ritmelli-voices \
  (https://github.com/ritmelli/ritmelli-voices) os arquivos do motor e das vozes, verificados por SHA-256, também sem \
  enviar nenhum dado seu. O GitHub é um serviço da Microsoft, sujeito à declaração de privacidade do GitHub \
  (https://docs.github.com/pt/site-policy/privacy-policies/github-general-privacy-statement). \
  %n- Sessões do Discord: só quando você abre um convite e durante uma sessão que você aceitou. Veja Sessões do \
  Discord. \
  %nA troca de voz é feita no seu computador: a sua voz é convertida ali mesmo, pela placa de vídeo, \
  e a voz convertida só vai para \
  onde o seu microfone já vai (o jogo ou a chamada). O ONNX Runtime, a biblioteca da Microsoft que executa os modelos, \
  vem com a telemetria da Microsoft ligada no Windows, e o Ritmelli a desliga. A DirectML, o componente da Microsoft \
  que leva essa conta para a placa de vídeo, segue os termos de licença da Microsoft (no arquivo TERCEIROS.txt, na \
  pasta do Ritmelli), que preveem a coleta de dados de uso pela Microsoft.
pt.UsageDataTitle=Dados de uso e relatórios de erro
pt.UsageDataText=A tela do Ritmelli pergunta e guarda localmente a sua escolha sobre o envio de dados de uso e \
  relatórios de erro (que você pode alterar depois em Dispositivos de áudio). \
  %nA partir da versão 1.0.0, o Ritmelli não envia dados de uso nem relatórios de erro, mesmo com a escolha ligada. \
  Quando o envio voltar, este texto será atualizado antes, na mesma versão. \
  %nAs versões até a 0.7.0 enviavam, com a escolha ligada, dados anônimos de uso (como uso diário, efeitos de voz, \
  saúde do som e código aleatório da instalação) para o PostHog (mantidos por até 1 ano) e relatórios de erro para o \
  Sentry (mantidos por até 90 dias), ambos armazenados na União Europeia; os detalhes completos estão na política da \
  versão 0.7.0 (https://github.com/ritmelli/ritmelli/blob/v0.7.0/PRIVACIDADE.md).
pt.SessionsTitle=Sessões do Discord
pt.SessionsText=Esta parte vale para as versões do Ritmelli que têm as sessões do Discord. Elas vêm prontas para usar, \
  mas nada acontece sozinho: o Ritmelli só se conecta ao servidor das sessões quando você abre um convite. \
  %nNuma sessão, as pessoas de uma chamada do Discord veem a música que toca, a fila e o volume do seu Ritmelli, e \
  podem mudá-los até você encerrar. Quando você abre um convite, o Ritmelli o envia a um serviço nosso \
  (session.ritmelli.com), que fica no Brasil, para mostrar de quem e de onde ele é. A sessão só começa se você aceitar \
  na tela. O Ritmelli então abre uma conexão cifrada com esse serviço: \
  %n- O que ele envia: o convite, a versão do Ritmelli, os dados da música que toca e das músicas da fila (título, \
  canal, álbum, duração, andamento, capa, identificador, ou o endereço, quando você colou um link, e, numa sugestão, a \
  música que a originou), a posição, o volume e a resposta de cada comando. Como em qualquer conexão, o servidor vê o \
  seu endereço IP. \
  %n- O que ele recebe: só comandos de música, como tocar, pausar, pular, voltar, pedir, mover e tirar músicas, mudar \
  ou abaixar o volume e tocar um bipe de teste. Uma música pedida é buscada pelo seu computador. \
  %n- O seu microfone: só nas versões em que a sessão tem essa opção, e só com a sua escolha, feita no aceite ou \
  durante a sessão. O som dele, sem a música e sem os efeitos de voz, vai para o nosso serviço, que entende os pedidos \
  e responde na chamada. O envio para quando você corta a voz no Ritmelli, se silencia no Discord, desliga o microfone \
  da sessão ou encerra a sessão. O aviso de que você se silenciou no Discord passa pelo nosso serviço e pode demorar: \
  até ele chegar, um trecho da sua voz ainda pode ser enviado e virar texto. Para parar na hora, corte a voz no \
  Ritmelli ou desligue o microfone da sessão. Um programa que já roda no seu computador, na sua conta do Windows ou em \
  outra aberta ao mesmo tempo, pode ouvir ou imitar o seu microfone, com ou sem uma sessão. \
  %nEmpresas que contratamos, algumas fora do Brasil, transformam em texto a fala de quem está na chamada e geram as \
  respostas. A lista delas, o que cada uma recebe e a política de cada uma estão em ritmelli.com/sessao/privacidade \
  (https://ritmelli.com/sessao/privacidade/). \
  %nO Ritmelli não envia a esse serviço a música em si, os seus arquivos, a sua prateleira nem os nomes dos seus \
  aparelhos. A música vai para a chamada pelo seu microfone, como sempre. O serviço também participa da chamada e \
  recebe o som dela: o seu chega ali com a música misturada, mesmo com o microfone da sessão desligado, e só serve \
  para conferir se a música está saindo. Esse som não vira texto. \
  %nGuardamos por até 90 dias a data, a duração, o motivo do fim, o uso e o custo de cada sessão; por até 30 dias, os \
  erros e a conta do Discord que a abriu. A conta de quem pede para não ser ouvido fica até a pessoa voltar atrás, e \
  sai das nossas cópias em até um dia. Não guardamos o áudio nem o texto do que foi dito. \
  %nA base é o seu consentimento, que você dá ao abrir e aceitar um convite e retira quando quiser: basta encerrar a \
  sessão. Quem tem menos de 18 anos precisa da autorização de um responsável. Para saber o que temos sobre você, \
  corrigir ou apagar, use o canal de Controlador dos dados, abaixo.
pt.ControllerTitle=Controlador dos dados
pt.ControllerText=Behling Informática Ltda., que publica o Ritmelli. Para tirar dúvidas sobre privacidade ou solicitar \
  a exclusão de dados enviados por versões anteriores da linha 0.x (informando o código da instalação em \
  %LOCALAPPDATA%\Ritmelli\metricas.json, se o arquivo existir), escreva para o e-mail que está na política de \
  privacidade (https://github.com/ritmelli/ritmelli/blob/main/PRIVACIDADE.md).
en.InternetTitle=Ritmelli privacy policy
en.InternetText=Ritmelli runs on your computer, and your phone talks to it directly on your local network. Ritmelli \
  and its installer connect to the internet in the following situations: \
  %n- YouTube and YouTube Music: when you search for, listen to, download, or request similar songs (and, for pasted \
  links from other sites, the site of the link); when it looks up the album track on YouTube Music for music videos in \
  autoplay and for record covers on your shelf (by title, with the channel name in front when the title doesn't \
  include it, except for regular uploads), loading covers from YouTube and YouTube Music image servers; to warm up the \
  connection to YouTube (youtube.com/robots.txt) and open a public YouTube video in a temporary headless Microsoft \
  Edge instance to obtain a visitor ID for playback and for a second try when YouTube refuses a download; and when you \
  choose Open on YouTube on the shelf. YouTube and YouTube Music are Google services, covered by Google's privacy \
  policy (https://policies.google.com/privacy). \
  %n- Updates on GitHub: the update task checks the public release manifest and its signature in ritmelli-releases \
  (https://github.com/ritmelli/ritmelli-releases) and, if there is a new version, downloads the installer listed in \
  the manifest, without sending any of your data. \
  %n- Voice changer voices on GitHub: the installer downloads the engine and voice files from ritmelli-voices \
  (https://github.com/ritmelli/ritmelli-voices), verified by SHA-256, also without sending any of your data. GitHub is \
  a Microsoft service, covered by the GitHub General Privacy Statement \
  (https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement). \
  %n- Discord sessions: only when you open an invite and during a session you accepted. See Discord sessions. \
  %nThe voice changer works on your computer: your voice is converted right there, on the graphics card, \
  and the converted voice only goes \
  where your microphone already goes (the game or the call). ONNX Runtime, the Microsoft library that runs the models, \
  comes with Microsoft telemetry turned on in Windows, and Ritmelli turns it off. DirectML, the Microsoft component \
  that runs those calculations on the graphics card, follows Microsoft's license terms (in the TERCEIROS.txt file, in \
  the Ritmelli folder), which provide for Microsoft collecting usage data.
en.UsageDataTitle=Usage data and error reports
en.UsageDataText=Ritmelli's interface asks and saves your choice about sending usage data and error reports locally \
  (you can change it later in Audio devices). \
  %nFrom version 1.0.0, Ritmelli does not send usage data or error reports, even when that option is turned on. When \
  sending returns, this policy will be updated first, in the same version. \
  %nVersions up to 0.7.0 sent, when that option was turned on, anonymous usage data (such as daily use, voice effects, \
  sound health, and a random installation ID) to PostHog (kept for up to 1 year) and error reports to Sentry (kept for \
  up to 90 days), both stored in the European Union; full details are in the version 0.7.0 policy \
  (https://github.com/ritmelli/ritmelli/blob/v0.7.0/PRIVACIDADE.md#ritmelli-privacy-policy).
en.SessionsTitle=Discord sessions
en.SessionsText=This part applies to versions of Ritmelli that have Discord sessions. They come ready to use, but \
  nothing happens on its own: Ritmelli only connects to the session server when you open an invite. \
  %nIn a session, the people in a Discord call see the song that is playing, the queue and the volume in your \
  Ritmelli, and can change them until you end it. When you open an invite, Ritmelli sends it to a service of ours \
  (session.ritmelli.com), located in Brazil, to show who and where it is from. The session only starts if you accept \
  it on the screen. Ritmelli then opens an encrypted connection to that service: \
  %n- What it sends: the invite, the Ritmelli version, the details of the song that is playing and of the songs in the \
  queue (title, channel, album, length, tempo, cover, ID, or the address, when you pasted a link, and, for a \
  suggestion, the song it came from), the position, the volume and the reply to each command. As with any connection, \
  the server sees your IP address. \
  %n- What it receives: only music commands, such as play, pause, skip, go back, request, move and remove songs, \
  change or lower the volume, and play a test beep. A requested song is searched for by your computer. \
  %n- Your microphone: only in versions where the session has this option, and only if you choose to, when you accept \
  or during the session. Its sound, without the music and without the voice effects, goes to our service, which \
  understands the requests and answers in the call. It stops when you mute your voice in Ritmelli, mute yourself in \
  Discord, turn off the session's microphone or end the session. The notice that you muted yourself in Discord comes \
  through our service and can take a moment: until it arrives, part of your voice can still be sent and turned into \
  text. To stop at once, mute your voice in Ritmelli or turn off the session's microphone. A program that already runs \
  on your computer, in your Windows account or in another one open at the same time, can listen to or imitate your \
  microphone, with or without a session. \
  %nCompanies we hire, some of them outside Brazil, turn the speech of the people in the call into text and generate \
  the answers. The list of companies, what each one receives and each one's policy are at \
  ritmelli.com/en/session/privacy (https://ritmelli.com/en/session/privacy/). \
  %nRitmelli doesn't send that service the music itself, your files, your shelf or the names of your devices. The \
  music goes to the call through your microphone, as always. The service is also in the call and receives its sound: \
  yours arrives there mixed with the music, even with the session's microphone off, and is only used to check that the \
  music is coming through. That sound is not turned into text. \
  %nFor up to 90 days, we keep the date, length, reason it ended, usage and cost of each session; for up to 30 days, \
  the errors and the Discord account that opened it. The account of anyone who asks not to be heard stays until they \
  change their mind, and leaves our backups within a day. We don't keep the audio or the text of what was said. \
  %nThe legal basis is your consent, which you give when you open and accept an invite and can withdraw at any time by \
  ending the session. Anyone under 18 needs permission from a parent or guardian. To see, correct or delete what we \
  have about you, use the contact under Data controller, below.
en.ControllerTitle=Data controller
en.ControllerText=Behling Informática Ltda., the publisher of Ritmelli. For questions about privacy, or to request the \
  deletion of data sent by earlier 0.x versions (please include the installation ID from \
  %LOCALAPPDATA%\Ritmelli\metricas.json, if that file exists), write to the e-mail in the privacy policy \
  (https://github.com/ritmelli/ritmelli/blob/main/PRIVACIDADE.md#ritmelli-privacy-policy).

[Code]
// S inside RTF, in ASCII: the memo page takes an AnsiString, which would lose each accent the code
// page of the PC does not have
function RtfText(S: String): String;
var
  I: Integer;
begin
  Result := '';
  for I := 1 to Length(S) do
    if Pos(Copy(S, I, 1), '\{}') > 0 then
      Result := Result + '\' + S[I]
    else if Ord(S[I]) > 126 then
      Result := Result + '\u' + IntToStr(Ord(S[I])) + '?'
    else
      Result := Result + S[I];
end;

// A section in RTF, in the font size of the wizard, which RTF counts in half points: the title
// larger and in bold, then the paragraphs, with a bullet on each item of a list
function PolicySection(Name: String): String;
var
  Lines: TArrayOfString;
  Size, I: Integer;
begin
  Size := WizardForm.Font.Size * 2;
  Result := '\pard\sb160\sa80\b\fs' + IntToStr(Size + 4) + ' ' + RtfText(CustomMessage(Name + 'Title')) +
            '\par\b0\fs' + IntToStr(Size) + ' ';
  Lines := StringSplit(CustomMessage(Name + 'Text'), [#13#10], stExcludeEmpty);
  for I := 0 to GetArrayLength(Lines) - 1 do
    if Copy(Lines[I], 1, 2) = '- ' then
      Result := Result + '\pard\fi-200\li200\tx200\sa100\bullet\tab ' + RtfText(Copy(Lines[I], 3, Length(Lines[I]))) + '\par '
    else
      Result := Result + '\pard\sa100 ' + RtfText(Lines[I]) + '\par ';
end;

<event('InitializeWizard')>
procedure PrivacyPage;
var
  Sections: TArrayOfString;
  Rtf: String;
  I: Integer;
begin
  if WizardSilent then
    Exit;
  Rtf := '{\rtf1\ansi\deff0{\fonttbl{\f0 ' + RtfText(WizardForm.Font.Name) + ';}}\f0';
  Sections := StringSplit('{#PolicySections}', [';'], stExcludeEmpty);
  for I := 0 to GetArrayLength(Sections) - 1 do
    Rtf := Rtf + PolicySection(Sections[I]);
  CreateOutputMsgMemoPage(wpLicense, CustomMessage('PrivacyTitle'), CustomMessage('PrivacyDescription'), '', AnsiString(Rtf + '}'));
end;
