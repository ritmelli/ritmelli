# Política de privacidade do Ritmelli

[English below](#ritmelli-privacy-policy)

O Ritmelli é executado no seu computador, e o seu celular se comunica diretamente com ele na sua rede local. O Ritmelli
e o seu instalador acessam a internet nas seguintes situações:

- **YouTube e YouTube Music:** quando você busca, ouve, baixa ou pede músicas parecidas (e, para links colados de outros
  sites, o site do link); quando ele busca a faixa de álbum no YouTube Music para clipes da fila automática e para as
  capas dos discos da prateleira (pelo título, com o nome do canal na frente quando o título não o traz, exceto em
  envios comuns), carregando as capas dos servidores de imagens do YouTube e do YouTube Music; quando ele procura um
  canal no YouTube Music pelo identificador da música atual no prato (mesmo quando pausada), da primeira música da
  fila ou de uma música baixada na segunda tentativa; ao preparar a conexão com
  o YouTube (`youtube.com/robots.txt` e a página inicial de `music.youtube.com`) e ao abrir um vídeo público do
  YouTube em uma instância temporária e sem janela
  do Microsoft Edge para obter um identificador de visitante para a reprodução e para uma nova tentativa quando o
  YouTube recusa um download; para conferir se o YouTube responde (`youtube.com/generate_204`), depois de uma busca que
  falhou ou quando você pede; e quando você escolhe **Abrir no YouTube** na prateleira. O YouTube e o YouTube Music são
  serviços do Google, sujeitos à [política de privacidade do Google](https://policies.google.com/privacy?hl=pt-BR).
- **Atualizações no GitHub:** a tarefa de atualização consulta no
  [ritmelli-releases](https://github.com/ritmelli/ritmelli-releases) o manifesto público das versões e a assinatura dele
  e, se houver uma versão nova, baixa o instalador listado no manifesto, sem enviar nenhum dado seu.
- **Vozes do pedal de troca de voz no GitHub:** o instalador baixa do
  [ritmelli-voices](https://github.com/ritmelli/ritmelli-voices) os arquivos do motor e das vozes, verificados por
  SHA-256, também sem enviar nenhum dado seu. O GitHub é um serviço da Microsoft, sujeito à
  [declaração de privacidade do GitHub](https://docs.github.com/pt/site-policy/privacy-policies/github-general-privacy-statement).

A troca de voz é feita no seu computador: a sua voz é convertida ali mesmo, pela placa de vídeo, e só vai para onde o
seu microfone já vai (o jogo ou a chamada). O ONNX Runtime, a biblioteca da Microsoft que executa os modelos, vem com a
telemetria da Microsoft ligada no Windows. O Ritmelli a desliga logo que a biblioteca abre, e de novo antes de abrir
cada modelo. Alguns avisos ainda podem chegar ao Windows: a versão da biblioteca, o nome e o driver da placa de vídeo e,
se houver, do processador neural (NPU), qual modelo é aberto, quanto ele é usado e, numa falha, a mensagem do
erro, que pode ter o caminho do arquivo no seu computador. O som da sua voz não vai em nenhum deles. O Windows os envia
ou não à Microsoft conforme as suas configurações de diagnóstico. A DirectML, o componente da Microsoft que leva essa
conta para a placa de vídeo, segue os termos de licença da Microsoft (no arquivo `TERCEIROS.txt`, na pasta do Ritmelli),
que preveem a coleta de dados de uso pela Microsoft.

## Dados de uso e relatórios de erro

A tela do Ritmelli pergunta e guarda localmente a sua escolha sobre o envio de dados de uso e relatórios de erro (que
você pode alterar depois em **Dispositivos de áudio**).

A partir da versão 1.0.0, o Ritmelli **não envia dados de uso nem relatórios de erro**, mesmo com a escolha ligada.
Quando o envio voltar, este texto será atualizado antes, na mesma versão.

As versões até a 0.7.0 enviavam, com a escolha ligada, dados anônimos de uso (como uso diário, efeitos de voz, saúde do
som e código aleatório da instalação) para o PostHog (mantidos por até 1 ano) e relatórios de erro para o Sentry
(mantidos por até 90 dias), ambos armazenados na União Europeia; os detalhes completos estão na
[política da versão 0.7.0](https://github.com/ritmelli/ritmelli/blob/v0.7.0/PRIVACIDADE.md).

## Controlador dos dados

Behling Informática Ltda., que publica o Ritmelli. Para tirar dúvidas sobre privacidade ou solicitar a exclusão de dados
enviados por versões anteriores da linha 0.x (informando o código da instalação em
`%LOCALAPPDATA%\Ritmelli\metricas.json`, se o arquivo existir), escreva para
[christianbehlingaraujo@gmail.com](mailto:christianbehlingaraujo@gmail.com).

---

# Ritmelli privacy policy

Ritmelli runs on your computer, and your phone talks to it directly on your local network. Ritmelli and its installer
connect to the internet in the following situations:

- **YouTube and YouTube Music:** when you search for, listen to, download, or request similar songs (and, for pasted
  links from other sites, the site of the link); when it looks up the album track on YouTube Music for music videos in
  autoplay and for record covers on your shelf (by title, with the channel name in front when the title doesn't include
  it, except for regular uploads), loading covers from YouTube and YouTube Music image servers; when it looks up a
  channel on YouTube Music using the ID of the current song on the deck (even when paused), the first song in the
  queue, or a song downloaded on the second try; to warm up the
  connection to YouTube (`youtube.com/robots.txt` and the home page of `music.youtube.com`) and open a public YouTube
  video in a temporary headless Microsoft
  Edge instance to obtain a visitor ID for playback and for a second try when YouTube refuses a download; to check
  whether YouTube answers (`youtube.com/generate_204`), after a search that failed or when you ask for it; and when you
  choose **Open on YouTube** on the shelf. YouTube and YouTube Music are Google services, covered by
  [Google's privacy policy](https://policies.google.com/privacy).
- **Updates on GitHub:** the update task checks the public release manifest and its signature in
  [ritmelli-releases](https://github.com/ritmelli/ritmelli-releases) and, if there is a new version, downloads the
  installer listed in the manifest, without sending any of your data.
- **Voice changer voices on GitHub:** the installer downloads the engine and voice files from
  [ritmelli-voices](https://github.com/ritmelli/ritmelli-voices), verified by SHA-256, also without sending any of your
  data. GitHub is a Microsoft service, covered by the
  [GitHub General Privacy Statement](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement).

The voice changer works on your computer: your voice is converted right there, on the graphics card, and only goes
where your microphone already goes (the game or the call). ONNX Runtime, the Microsoft library that runs the models,
comes with Microsoft telemetry turned on in Windows. Ritmelli turns it off as soon as the library opens, and again
before it opens each model. A few events can still reach Windows: the version of the library, the name and the driver of
the graphics card and, if the PC has one, of the neural processor (NPU), which model opens, how much it is used
and, when something fails, the error message, which can have the path of the file on your computer. The sound of your
voice is in none of them. Windows sends them to Microsoft or not according to your diagnostics settings. DirectML, the
Microsoft component that runs those calculations on the graphics card, follows Microsoft's license terms (in the
`TERCEIROS.txt` file, in the Ritmelli folder), which provide for Microsoft collecting usage data.

## Usage data and error reports

Ritmelli's interface asks and saves your choice about sending usage data and error reports locally (you can change it
later in **Audio devices**).

From version 1.0.0, Ritmelli **does not send usage data or error reports**, even when that option is turned on. When
sending returns, this policy will be updated first, in the same version.

Versions up to 0.7.0 sent, when that option was turned on, anonymous usage data (such as daily use, voice effects, sound
health, and a random installation ID) to PostHog (kept for up to 1 year) and error reports to Sentry (kept for up to 90
days), both stored in the European Union; full details are in the
[version 0.7.0 policy](https://github.com/ritmelli/ritmelli/blob/v0.7.0/PRIVACIDADE.md#ritmelli-privacy-policy).

## Data controller

Behling Informática Ltda., the publisher of Ritmelli. For questions about privacy, or to request the deletion of data
sent by earlier 0.x versions (please include the installation ID from `%LOCALAPPDATA%\Ritmelli\metricas.json`, if that
file exists), write to [christianbehlingaraujo@gmail.com](mailto:christianbehlingaraujo@gmail.com).
