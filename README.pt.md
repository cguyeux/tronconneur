# Segmentador de chamadas de emergência: guia de instalação e de utilização

*Version française : [README.md](README.md). English: [README.en.md](README.en.md)*

*Este texto ainda não foi revisto por um falante nativo de português: as correções são bem-vindas.*

Esta ferramenta constrói, a partir de gravações de chamadas de emergência, um corpus de trabalho sem identificadores.
Reconhece a língua de cada chamada, divide-a em segmentos com cerca de uma frase, transcreve cada segmento, põe de lado
todos os segmentos em que deteta um identificador (nome, morada, número, idade…) e permite depois que uma pessoa ouça os
restantes e os aprove. Os segmentos aprovados são ordenados por língua.

É distribuída como uma imagem Docker **autónoma**: o interpretador, a aplicação web e todos os modelos de IA estão lá
dentro. Nunca contacta a Internet, funciona num servidor sem acesso à rede e não precisa de placa gráfica. As gravações
e os resultados ficam no disco do servidor.

Projeto IAppels, instituto FEMTO-ST (CNRS UMR 6174), Université Marie et Louis Pasteur. **Versão alfa**: destinada a
ensaios por operadores, ainda não a uma utilização em produção.

## Antes de começar

- As páginas web estão disponíveis em **português, inglês, espanhol e francês** (lista no topo de cada página). Os textos
  em português e em espanhol ainda não foram revistos por um falante nativo.
- O script de instalação `install.sh` apresenta as mensagens em francês, inglês ou português. Segue a língua do sistema
  (francês quando nenhuma está definida); `sudo LANGUE=pt sh install.sh` impõe o português.
- Línguas das chamadas tratadas: francês, inglês, alemão, espanhol, polaco, russo, italiano, árabe e português.
  **O português só foi experimentado em seis frases de fala lida de um corpus público** (português do Brasil, corpus
  FLEURS, convertidas para qualidade telefónica). Não foi experimentada nenhuma chamada de emergência nem nenhum sotaque
  europeu, e a proporção de identificadores não detetados nesta língua não foi medida. Todos os segmentos têm de ser
  ouvidos antes de qualquer partilha.

## Instalação (servidor Debian ou outro Linux de 64 bits com Docker)

Requisitos: 8 GB de memória, 12 GB de espaço livre em disco, Docker instalado (pacotes `docker-ce`:
https://docs.docker.com/engine/install/debian/) e acesso à Internet durante a transferência da imagem (cerca de 2,5 GB).

```
git clone https://github.com/cguyeux/tronconneur.git
cd tronconneur
sudo LANGUE=pt sh install.sh
```

O script transfere a imagem da página de versões deste repositório, verifica as somas SHA-256, carrega-a no Docker, cria
a pasta de dados `/srv/tronconneur` (com `source/` e `cible/`, a pasta de destino), gera um token de acesso, inicia a
ferramenta e apresenta a **ligação a dar aos operadores**:

```
http://NOME-DO-SERVIDOR:8765/lancement.html?t=TOKEN
```

A ligação contém o token e o servidor recusa qualquer pedido sem ele. Não a publique. `sudo sh install.sh lien`
volta a apresentá-la; o token fica guardado em `/srv/tronconneur/.jeton`. Para passar a interface para português, use a
lista no topo da página; o navegador memoriza a escolha.

### Servidor sem acesso à Internet

Num computador com acesso, transfira `SHA256SUMS` e todos os ficheiros `tronconneur-<versão>.tar.gz.part*` da página de
versões, verifique-os e junte-os, copie o resultado para o servidor com um clone do repositório e instale a partir do
ficheiro:

```
sha256sum -c SHA256SUMS
cat tronconneur-0.3.0a9.tar.gz.part* > tronconneur-0.3.0a9.tar.gz
sudo IMAGE_FICHIER=tronconneur-0.3.0a9.tar.gz sh install.sh
```

### Comandos e variáveis do script

| Comando | Efeito |
|---|---|
| `sudo sh install.sh` | instalar e iniciar |
| `sudo sh install.sh lien` | voltar a apresentar a ligação dos operadores |
| `sudo sh install.sh etat` | estado do contentor |
| `sudo sh install.sh arreter` / `demarrer` | parar / iniciar (os dados são conservados) |
| `sudo sh install.sh maj` | passar à versão indicada por `VERSION` |
| `sudo sh install.sh diagnostic` | descrever a máquina e a ferramenta, sem alterar nada |

Variáveis a colocar antes do comando: `DONNEES` (pasta de dados, por omissão `/srv/tronconneur`), `PORT` (por omissão
8765), `ADRESSE` (endereço do servidor onde a porta é publicada, ver Segurança), `VERSION`, `IMAGE_FICHIER`, `LANGUE`
(`fr`, `en` ou `pt`).

## Para os operadores

1. **Carregue as gravações** (wav, mp3, m4a, ogg, flac…) a partir da página inicial: escolha os ficheiros ou arraste-os
   para «Carregar gravações». Ficam numa subpasta por lote (`/srv/tronconneur/source/depot/<lote>` no servidor) e as
   pastas de origem e de destino preenchem-se sozinhas. Também é possível copiar ficheiros diretamente para
   `/srv/tronconneur/source`.
2. **Abra a ligação** num navegador (Firefox, Chrome ou Edge). A página inicial já propõe a pasta de origem
   (`/donnees/source`, que é `/srv/tronconneur/source` visto de dentro do contentor) e uma pasta de destino
   (`/donnees/cible/passe-1`); mude o nome em cada lote. As definições (perfil da máquina, modelos, línguas, categorias
   excluídas) estão na página «Definições (administrador)»; uma vez guardadas, aplicam-se a todos os postos. Essa página
   não tem palavra-passe própria: quem tiver a ligação pode abri-la. As definições por omissão são adequadas. Sem placa
   gráfica, conte cerca de 2,5 vezes a duração do áudio com o modelo de transcrição mais preciso.
3. Clique em **Iniciar**; o progresso é apresentado. Pode fechar a página e voltar, o tratamento continua.
4. Quando a passagem terminar, **abra a validação**: ouça cada segmento considerado sem identificadores (Espaço),
   aprove-o (V) ou rejeite-o (I); uma decisão pode ser anulada (U). Os segmentos aprovados passam para
   `final/<língua>/` na pasta de destino, com a transcrição; os rejeitados para `rejete/`; os que a ferramenta excluiu
   ficam em `non_anonymise/`.
5. Terminada a validação, **«Produzir o corpus consolidado»** (ou `tronconneur consolider <destino>`) junta os segmentos
   aprovados que se seguem numa chamada em gravações mais longas, em `consolide/`, ao lado de `final/`, que não muda.

A definição «Duração mínima de escuta» (3 segundos por omissão, 0 para a desativar) exclui os segmentos mais curtos,
tenha ou não sido detetado um identificador; um segmento assim excluído pode ser recuperado como os outros.

A deteção de identificadores ajuda a fazer a triagem e não garante nada: é a escuta que torna um segmento partilhável.
Um segmento rejeitado nunca se perde: é movido, não apagado.

### Recuperar um segmento excluído por engano (dois ouvintes)

No separador «Excluídos pela ferramenta» da página de validação, pode ser recuperado um segmento excluído sem nenhuma
entidade detetada, ou com uma única entidade «pessoa». Cada ouvinte escreve o seu nome no topo da página e responde «Sem
identificador» (V) ou «Com identificador» (I); a resposta pode ser retirada (U). O segmento entra em `final/<língua>/`
quando dois ouvintes com nomes diferentes o consideraram sem identificador; um único «Com identificador» mantém-no de
fora. Os segmentos excluídos por uma regra (telefone, correio eletrónico…), com várias entidades ou com uma entidade de
outra categoria não podem ser recuperados. A ferramenta compara os nomes escritos e não verifica identidades. As
categorias «idade» e «data» são sempre procuradas.

### Termos proibidos próprios do local

Na página das definições, o administrador pode introduzir uma lista de termos (nomes de edifícios ou de pessoas,
elementos de segurança do local), um por linha; qualquer segmento cuja transcrição contenha um deles é excluído. A
comparação ignora maiúsculas, acentos e pontuação e tolera pequenos erros de transcrição. É apenas uma ajuda: nas nossas
medições, cerca de metade dos nomes foi transcrita de forma demasiado diferente para ser reconhecida. A escuta continua
a ser necessária.

## O que pode sair do serviço e o que tem de ficar

Apenas `final/` e as gravações de `consolide/` se destinam a sair do serviço, ao abrigo de um protocolo.

| Pasta ou ficheiro do destino | Conteúdo | Estatuto |
|---|---|---|
| `final/<língua>/` | segmentos aprovados pela escuta, transcrições, `README.md` sem caminhos de origem | pode ser partilhado ao abrigo de um protocolo |
| `consolide/<língua>/`, `consolide/README.md` | gravações reunidas, respetivo `.txt`, README sem caminhos de origem | pode ser partilhado ao abrigo de um protocolo |
| `consolide/manifeste.json` | nomes dos segmentos, textos e o texto das entidades detetadas | nunca |
| `source/` (fora do destino) | gravações originais | nunca |
| `manifeste.json`, `README.md` do destino | ligação entre cada segmento e a chamada de origem, decisões e motivos | nunca: permite a reidentificação |
| `<língua>/non_anonymise/` | segmentos excluídos pela ferramenta | nunca |
| `<língua>/rejete/` | segmentos rejeitados pela escuta | nunca |
| `<língua>/anonymise/` | candidatos ainda não ouvidos | nunca |
| `.travail/` | cache: todas as transcrições, delimitações e pontuações | nunca |
| `validation.jsonl`, `controle.jsonl`, `repechage.jsonl`, `echantillon_ecoute.json` | registos das decisões humanas | conservar; partilhar apenas contagens |

Duas reservas. Um segmento aprovado continua a ser uma gravação de voz, e a sua transcrição pode conter um identificador
em que o ouvinte não reparou: o corpus está sem identificadores, **não é anónimo**, e o protocolo tem de o dizer. Os
nomes dos segmentos conservam o número da chamada: não revelam o ficheiro de origem, mas mostram que segmentos provêm da
mesma chamada.

## Atualizar, parar, desinstalar

```
git pull
sudo sh install.sh maj
sudo sh install.sh arreter
sudo docker rm -f tronconneur && sudo docker image rm tronconneur:0.3.0a9    # desinstalar; /srv/tronconneur é conservado
```

## Segurança

O tráfego é HTTP simples na rede local: numa rede partilhada, coloque a ferramenta atrás do proxy inverso HTTPS da sua
organização. **O Docker publica a porta contornando a firewall do servidor** (ufw, nftables): num servidor que também
tenha uma interface pública, defina `ADRESSE` com o endereço da rede local (`sudo ADRESSE=192.168.1.10 sh install.sh`),
ou `ADRESSE=127.0.0.1` para abrir a ferramenta apenas à própria máquina; sem `ADRESSE`, a porta fica aberta em todas as
interfaces. Qualquer pedido de dados exige o token. O contentor é executado sem privilégios, não precisa de rede de saída
e não contém dados de chamadas.

## Comunicar um problema ou um ensaio

```
sudo LANGUE=pt sh install.sh diagnostic
```

O comando não altera nada e descreve o sistema, o processador, a memória, o espaço livre, a versão do Docker, a imagem e
o contentor. A saída pode ser copiada tal e qual para uma mensagem: não contém o token, nem registos, nem nomes de
gravações. Junte a mensagem de erro apresentada, a duração de uma passagem e o navegador usado no posto do operador.
