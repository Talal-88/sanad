# Web app

`sanad serve` runs a chat page and its API on your machine. Build the page once (it needs
Node.js 24), then start the server:

```powershell
npm ci --prefix web
```

```powershell
npm run --prefix web build
```

```powershell
uv run sanad serve
```

Open <http://127.0.0.1:8000> and ask in Arabic or English. The answer appears as the model
writes it, right to left for an Arabic question. Each citation is a button that opens the
passage it cites, with a link that opens the PDF at that page. `--port` changes the port.

![An English question about technology in healthcare, answered in English. The answer cites passage 1 from the English edition and passage 3 from the Arabic edition; the Arabic passage is open and reads right to left.](images/web-english-question.png)

*An English question answered from both editions, with the cited Arabic passage open. The
short lines at the end of the passage are the labels of an infographic on that page.*

To work on the page, keep `sanad serve` running and start Vite's dev server beside it. It
reloads the page on every change and passes `/api` requests on to `sanad serve`:

```powershell
npm run --prefix web dev
```

Then open <http://localhost:5173>.

## How the web app works

- The server loads BGE-M3, the index and the Ollama client once, at start-up. It answers one
  question at a time, because on a CPU two answers at once would both be slow; a question
  sent while another is being answered gets a "busy" reply.
- `POST /api/ask` streams server-sent events: `sources` as soon as retrieval is done, then
  `thinking` and `text` pieces as the model writes them, then `done` with the cited sources
  and timings, or an `error`. `withdrawn` clears the text sent so far, when the model ends
  its reply by saying the sources do not answer; the not-found message follows. The
  browser's `EventSource` can only send GET requests, so the page reads the stream from
  `fetch` and parses the events itself.
- Stop closes the request. Ollama sends nothing while it reads the prompt, which can take
  more than a minute, so the server does not wait for the model's next words: it shuts down
  its connection to Ollama, which makes Ollama stop, and frees the slot at once.
- `GET /api/documents/{id}` serves the source PDFs. Citation links add `#page=N`, which the
  browser's PDF viewer uses to open the right page.
- `GET /api/health` reports the index, the documents and whether Ollama has the model, and
  the page shows a banner when it does not.

## Measured

One session on the CPU-only machine used above (16 GB RAM, `qwen3:4b-instruct`, default
settings), timed by a script that called the API and by the page itself:

| Step | Result |
|---|---|
| Start-up: loading BGE-M3 and the index | 23.6 s and 25.4 s (two starts) |
| English question on the health sector | passages after 0.5 s, first words after 43.9 s, done after 64.3 s (prompt 1,853 tokens, answer 185) |
| Arabic question on education and research | passages after 0.2 s, first words after 79.5 s, done after 113.5 s (prompt 3,855 tokens, answer 216) |
| In the page: Arabic question on the labour market | done after 87 s |
| In the page: English question asked again right after Stop | done after 56 s |
| A second question while one is being answered | refused as busy in 5 ms |
| Stop while Ollama reads the prompt | the server's read ended 1 ms after the socket was shut down |

Ollama does not stop instantly once the connection has gone. In one test a tiny request sent
straight after a stop took 17.4 s, against 2.2 s and 2.6 s when Ollama was idle. Ollama seems
to finish the part of the prompt it is reading before it notices.

## Limitations of the web app

- There is no login and no HTTPS. The server is for one person on one machine and listens on
  127.0.0.1 unless told otherwise.
- Only one question is answered at a time.
- After a stop, Ollama can take some seconds to let go (see above), so a question asked
  straight away may start a little late.
- Opening the PDF at the cited page relies on the browser's PDF viewer supporting `#page=`.
