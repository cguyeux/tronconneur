# Emergency call segmenter: installation and user guide

*Version française : [README.md](README.md)*

This tool builds a working corpus with identifiers removed from recordings of emergency calls. It recognises the
language of each call, cuts it into segments about one sentence long, transcribes each segment, sets aside every segment
in which it detects an identifier (name, address, number, age…), and then lets a person listen to the remaining segments
and approve them. Approved segments are sorted by language.

It is delivered as a **self-contained** Docker image: the interpreter, the web application and all the AI models are
inside. It never contacts the Internet, runs on a server with no network access and needs no graphics card. Recordings
and results stay on the server's disk.

IAppels project, FEMTO-ST Institute (CNRS UMR 6174), Université Marie et Louis Pasteur. **Alpha version**: meant for
trials by operators, not yet for production use.

## Before you start

- The web pages are available in **English, Portuguese, Spanish and French** (list at the top of each page). The
  Portuguese and Spanish wording has not yet been reviewed by a native speaker: corrections are welcome.
- The installation script `install.sh` prints its messages **in French**. The main ones are translated below.
- Call languages handled: French, English, German, Spanish, Polish, Russian, Italian, Arabic and Portuguese.
  **Portuguese has only been tried on six sentences of read public speech** (Brazilian Portuguese, FLEURS corpus,
  converted to telephone quality). No emergency call and no European accent has been tried, and the share of identifiers
  missed in this language has not been measured. Every segment must be listened to before anything is shared.

## Installation (Debian or another 64-bit Linux server with Docker)

Requirements: 8 GB of memory, 12 GB of free disk space, Docker installed (`docker-ce` packages:
https://docs.docker.com/engine/install/debian/), and Internet access while the image is downloaded (about 2.5 GB).

```
git clone https://github.com/cguyeux/tronconneur.git
cd tronconneur
sudo sh install.sh
```

The script downloads the image from the releases page of this repository, checks its SHA-256 sums, loads it into Docker,
creates the data folder `/srv/tronconneur` (with `source/` and `cible/`, the output folder), draws an access token,
starts the tool and prints the **link to give to the operators**:

```
http://SERVER-NAME:8765/lancement.html?t=TOKEN
```

The link contains the token and the server refuses any request without it. Do not publish it. `sudo sh install.sh lien`
prints it again; the token is kept in `/srv/tronconneur/.jeton`. To switch the interface to English, use the list at the
top of the page; the browser remembers the choice.

### Server without Internet access

On a connected machine, download `SHA256SUMS` and all the `tronconneur-<version>.tar.gz.part*` files from the releases
page, check and join them, copy the result to the server with a clone of the repository, then install from the file:

```
sha256sum -c SHA256SUMS
cat tronconneur-0.3.0a9.tar.gz.part* > tronconneur-0.3.0a9.tar.gz
sudo IMAGE_FICHIER=tronconneur-0.3.0a9.tar.gz sh install.sh
```

### Script commands, settings and messages

| Command | Effect |
|---|---|
| `sudo sh install.sh` | install and start |
| `sudo sh install.sh lien` | print the operators' link again |
| `sudo sh install.sh etat` | state of the container |
| `sudo sh install.sh arreter` / `demarrer` | stop / start (data is kept) |
| `sudo sh install.sh maj` | move to the version given by `VERSION` |
| `sudo sh install.sh diagnostic` | describe the machine and the tool, without changing anything |

Variables to put before the command: `DONNEES` (data folder, default `/srv/tronconneur`), `PORT` (default 8765),
`ADRESSE` (server address on which the port is published, see Security), `VERSION`, `IMAGE_FICHIER`.

| Message | Meaning |
|---|---|
| `téléchargement de …` | downloading |
| `empreintes vérifiées` | checksums verified |
| `empreintes SHA256 fausses : téléchargement corrompu` | wrong checksums: the download is corrupted, run it again |
| `chargement de l'image dans Docker (quelques minutes)…` | loading the image into Docker (a few minutes) |
| `moins de 3 Go libres dans …` | less than 3 GB free: free some space or set `DONNEES` to a larger disk |
| `Docker est installé mais inaccessible` | run the script with `sudo` |
| `conteneur … démarré sur le port …` | container started on port … |
| `Lien à donner aux opérateurs` | link to give to the operators |
| `ERREUR : …` | error |

## For operators

1. **Upload the recordings** (wav, mp3, m4a, ogg, flac…) from the start page: choose the files or drag them into
   "Upload recordings". They go into one sub-folder per batch (`/srv/tronconneur/source/depot/<batch>` on the server),
   and the source and output folders fill in by themselves. Copying files directly into `/srv/tronconneur/source` also
   works.
2. **Open the link** in a browser (Firefox, Chrome or Edge). The start page already proposes the source folder
   (`/donnees/source`, which is `/srv/tronconneur/source` seen from inside the container) and an output folder
   (`/donnees/cible/passe-1`); change its name for each batch. Settings (machine profile, models, languages, excluded
   categories) are on the "Settings (administrator)" page; once saved, they apply to every workstation. That page has no
   separate password: anyone holding the link can open it. The default settings are suitable. Without a graphics card,
   allow about 2.5 times the duration of the audio with the most accurate transcription model.
3. Click **Go**; progress is displayed. You can close the page and come back, processing continues.
4. When the run is finished, **open validation**: listen to each segment judged free of identifiers (Space), approve it
   (V) or reject it (I); a decision can be undone (U). Approved segments are moved to `final/<language>/` in the output
   folder, with their transcript; rejected ones to `rejete/`; those the tool set aside stay in `non_anonymise/`.
5. Once validation is over, **"Build the consolidated corpus"** (or `tronconneur consolider <output>`) joins approved
   segments that follow each other in a call into longer recordings, in `consolide/`, next to `final/`, which is left
   unchanged.

The "minimum listening duration" setting (3 seconds by default, 0 to switch it off) sets aside segments that are shorter,
whether or not an identifier was seen in them; such a segment can be rescued like the others.

Identifier detection helps with sorting and guarantees nothing: listening is what makes a segment shareable. A rejected
segment is never lost: it is moved, not deleted.

### Rescuing a segment set aside by mistake (two listeners)

In the "Excluded by the tool" tab of the validation page, a segment set aside with no entity detected, or with a single
"person" entity, can be rescued. Each listener types their name at the top of the page and answers "No identifier" (V) or
"Identifier present" (I); the answer can be withdrawn (U). The segment enters `final/<language>/` once two listeners with
different names have judged it free of identifiers; a single "identifier present" keeps it out. Segments set aside by a
rule (telephone, email…), with several entities or with one entity of another category cannot be rescued. The tool
compares the names typed and does not check identities. The "age" and "date" categories are always searched for.

### Site-specific banned terms

On the settings page the administrator can enter a list of terms (names of buildings or people, security items of the
site), one per line; any segment whose transcript contains one of them is set aside. The comparison ignores case, accents
and punctuation and tolerates small transcription errors. It is an aid only: in our measurements, about half of the names
were transcribed too differently to be recognised. Listening remains necessary.

## What may leave your service and what must stay

Only `final/` and the recordings in `consolide/` are meant to leave the service, under an agreement.

| Folder or file of the output | Content | Status |
|---|---|---|
| `final/<language>/` | segments approved by listening, transcripts, `README.md` without source paths | may be shared under an agreement |
| `consolide/<language>/`, `consolide/README.md` | joined recordings, their `.txt`, README without source paths | may be shared under an agreement |
| `consolide/manifeste.json` | segment names, texts, and the text of detected entities | never |
| `source/` (outside the output) | original recordings | never |
| `manifeste.json`, `README.md` of the output | link between each segment and its source call, decisions and reasons | never: allows re-identification |
| `<language>/non_anonymise/` | segments set aside by the tool | never |
| `<language>/rejete/` | segments rejected by listening | never |
| `<language>/anonymise/` | candidates not yet listened to | never |
| `.travail/` | cache: all transcripts, boundaries and scores | never |
| `validation.jsonl`, `controle.jsonl`, `repechage.jsonl`, `echantillon_ecoute.json` | logs of human decisions | keep them; share counts only |

Two reservations. An approved segment is still a voice recording, and its transcript may contain an identifier that the
listener did not notice: the corpus has identifiers removed, it is **not anonymous**, and the agreement must say so.
Segment names keep the number of the call: they do not reveal the source file, but they show which segments come from the
same call.

## Update, stop, uninstall

```
git pull
sudo sh install.sh maj
sudo sh install.sh arreter
sudo docker rm -f tronconneur && sudo docker image rm tronconneur:0.3.0a9    # uninstall; /srv/tronconneur is kept
```

## Security

Traffic is plain HTTP on the local network: on a shared network, put the tool behind your organisation's HTTPS reverse
proxy. **Docker publishes the port bypassing the server's firewall** (ufw, nftables): on a server that also has a public
interface, set `ADRESSE` to the local network address (`sudo ADRESSE=192.168.1.10 sh install.sh`), or
`ADRESSE=127.0.0.1` to open the tool to the machine itself only; without `ADRESSE`, the port is open on all interfaces.
Every data request requires the token. The container runs without privileges, needs no outgoing network and contains no
call data.

## Reporting a problem or a trial

```
sudo sh install.sh diagnostic
```

It changes nothing and describes the system, processor, memory, free space, Docker version, image and container. Its
output can be pasted as is into a message: it contains neither the token, nor logs, nor any recording name. Please add
the error message shown, the duration of a run and the browser used on the operator's workstation.
