# Easy Transfer – server

Codice del server di [Easy Transfer](https://smartwebtools.dev/EasyTransfer/) (Smart Web Tools), acceso su Amazon AWS, zona Milano (`eu-south-1`).

La pagina del sito è in `EasyTransfer/index.html`, nel repository `smartwebtools-it.github.io`.

## Come è fatto

| Parte | Nome | Impostazioni |
|---|---|---|
| Funzione Lambda | `easytransfer-signaling` | Python 3.12, 256 MB, 30 secondi, codice in `index.py` |
| Indirizzo WebSocket | `easytransfer-signaling-ws` | stage `prod`, massimo 50 richieste al secondo |
| Tabella DynamoDB | `easytransfer-connections` | a consumo, indice `roomId-index`, scadenza automatica su `expiresAt` |
| Archivio S3 | `easytransfer-temp-…` | privato, tutto ciò che è in `temp/` scade comunque dopo 1 giorno |
| EventBridge Scheduler | `easytransfer-delete-…` | cancella ogni file alla sua scadenza |

Variabili della funzione: `TABLE_NAME`, `BUCKET_NAME`, `SCHEDULER_ROLE_ARN`.

## Regole

- Il server accetta collegamenti solo dalle pagine di `https://smartwebtools.dev`.
- I file passano dal server solo se il collegamento diretto tra i dispositivi non riesce, e arrivano già cifrati.
- Massimo circa 100 MB per file.
- Il file viene cancellato 3 minuti dopo la fine del caricamento, o entro 15 minuti se l'invio si interrompe.

Modificare `index.py` qui non aggiorna il server: il codice va caricato anche nella funzione Lambda.
