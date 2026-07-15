# LiveSubTranslator

App desktop Windows leggera che:
1. Cattura in tempo reale l'audio di sistema (funziona con **qualunque** player/sito: YouTube, Twitch, Kick, ecc. — non serve un'estensione per sito).
2. Trascrive il parlato in locale con **Whisper** (nessun audio inviato a terzi).
3. Se la lingua rilevata non è italiano, traduce in locale con **Argos Translate** (motore neurale open-source, offline, gratuito — nessun testo inviato a terzi).
4. Mostra tutto in un overlay sempre in primo piano e scrive in tempo reale (a blocchi) su una pagina **OneNote**.

## Limiti da conoscere

- La traduzione con **Argos Translate** avviene frase per frase, senza contesto tra una frase e l'altra: la resa di modi di dire, gergo e coerenza terminologica è più debole rispetto a un traduttore basato su LLM. Al primo utilizzo di ogni coppia di lingue serve una connessione internet per scaricare il pacchetto lingua (qualche decina di MB); dopo il download la traduzione funziona interamente offline.
- La trascrizione avviene a **livello di frase** (quando viene rilevata una pausa nel parlato), con una latenza tipica di 1-4 secondi — come i sottotitoli live di YouTube. Non esiste un output letteralmente istantaneo parola-per-parola con Whisper.
- Le scritture su OneNote sono **raggruppate** ogni `ONENOTE_FLUSH_SECONDS` secondi (default 8), non per ogni singola riga, per rispettare i limiti di Microsoft Graph.
- Funziona solo su **Windows** (usa la cattura audio WASAPI loopback).

## 1. Installazione

```powershell
cd LiveSubTranslator
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

> Nota: `faster-whisper` (tramite `ctranslate2`) su Windows a volte richiede il
> [Visual C++ Redistributable](https://aka.ms/vs/17/release/vc_redist.x64.exe) installato.

## 2. Configurazione base

```powershell
copy .env.example .env
```

`WHISPER_MODEL_SIZE` determina la qualità/velocità della trascrizione:
- `small` (default): buon compromesso su CPU.
- `medium` / `large-v3`: più precisi ma più lenti (consigliata una GPU NVIDIA con `WHISPER_DEVICE=cuda`).

## 3. Registrare l'app su Azure (necessario per OneNote)

L'integrazione OneNote usa Microsoft Graph API. Serve un'app registrata gratuitamente sul tuo account Microsoft — questo passaggio va fatto manualmente:

1. Vai su **[portal.azure.com](https://portal.azure.com)** e accedi con il tuo account Microsoft (lo stesso di OneNote).
2. Cerca **"Microsoft Entra ID"** (ex Azure AD) → nel menu a sinistra **"App registrations"** → **"New registration"**.
3. Compila:
   - **Name**: `LiveSubTranslator` (o quello che preferisci).
   - **Supported account types**: scegli *"Accounts in any organizational directory and personal Microsoft accounts"* (necessario se usi OneNote personale, non aziendale).
   - **Redirect URI**: lascia vuoto (non serve, si usa il device-code flow).
4. Premi **Register**. Nella pagina "Overview" copia il **Application (client) ID**.
5. Vai su **"Authentication"** → **"Advanced settings"** → attiva **"Allow public client flows"** su **Yes** → Salva. (Necessario per il login a device-code senza client secret.)
6. Vai su **"API permissions"** → **"Add a permission"** → **"Microsoft Graph"** → **"Delegated permissions"** → cerca e seleziona **`Notes.ReadWrite`** → **"Add permissions"**.
7. Incolla il **Client ID** copiato al punto 4 in `.env` come `AZURE_CLIENT_ID`.
8. Lascia `AZURE_TENANT_ID=consumers` se usi un account Microsoft personale (outlook.com/hotmail/live). Se il tuo OneNote è su un account aziendale/scuola, usa `AZURE_TENANT_ID=organizations` (o l'ID del tuo tenant).

## 4. Scegliere la sezione OneNote di destinazione

Non è obbligatorio impostare `ONENOTE_SECTION_ID` in `.env`: all'avvio di `main.py` l'app elenca automaticamente notebook e sezioni disponibili in un menu a tendina nella barra in basso ("Notebook › Sezione"), da cui puoi scegliere prima di premere "Avvia". La prima volta che l'app deve fare login su Microsoft ti verrà mostrato un **codice** e l'indirizzo `https://microsoft.com/devicelogin`: apri quel link in un browser, inserisci il codice ed effettua il login con lo stesso account Microsoft di OneNote. Il token viene salvato in `token_cache.bin` per i login successivi (silenziosi). La selezione nel menu a tendina non viene ricordata tra un avvio e l'altro: se non scegli nulla, si usa `ONENOTE_SECTION_ID` da `.env` come default.

In alternativa, per impostare `ONENOTE_SECTION_ID` manualmente o per un test rapido di scrittura:

```powershell
python scripts/test_onenote.py
```

Lo script elenca notebook/sezioni con i relativi ID (da copiare in `.env` come `ONENOTE_SECTION_ID`, se preferisci fissarlo) e, se già impostato, scrive una riga di prova sulla pagina "Live Subtitles" per confermare che tutto funzioni.

## 5. Verificare la cattura audio

```powershell
python scripts/test_audio.py
```

Fai partire un video mentre lo script registra 5 secondi, poi riascolta il file `test_capture.wav` generato per confermare che contenga l'audio.

Se lo script non cattura nulla, imposta `AUDIO_DEVICE_NAME` in `.env` con il nome (anche parziale) del dispositivo di output corretto (lo script ne stampa l'elenco).

## 6. Avvio

```powershell
python main.py
```

Si apre un overlay sempre in primo piano. Premi **▶ Avvia**: la prima volta il download/caricamento del modello Whisper può richiedere qualche minuto. Da quel momento, mentre guardi un video in una lingua straniera su YouTube/Twitch/Kick/ecc., vedrai apparire l'originale e la traduzione italiana, e la pagina OneNote si aggiornerà automaticamente ogni pochi secondi.

Se il video è già in italiano, la traduzione viene saltata automaticamente (viene mostrato solo l'originale).

## Struttura del progetto

```
main.py                 # avvio
app.py                  # pipeline: code/thread che collegano i moduli
config.py               # lettura .env
audio/capture.py        # cattura audio di sistema (WASAPI loopback)
audio/chunker.py        # segmentazione per pause di parlato
transcription/whisper_engine.py  # trascrizione locale (faster-whisper)
translation/argos_translator.py # traduzione locale IT (Argos Translate)
onenote/auth.py          # login Microsoft (device-code flow)
onenote/writer.py        # scrittura a blocchi su OneNote (Graph API)
ui/overlay.py             # overlay sottotitoli + controlli
scripts/test_audio.py     # verifica cattura audio
scripts/test_onenote.py   # verifica login + scrittura OneNote
```
