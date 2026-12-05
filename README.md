# CallLedger

CallLedger audits synthetic repayment reminder calls for Yubi’s voice agent safety challenge. The local reviewer shows the original words, the reason for each alert, and the evidence available at that point.

## Start the packaged sample

On Windows x64 with CPython 3.12 and pip installed, extract the release ZIP and run this command from the extracted folder.

```powershell
python -m src sample
```

The command verifies the bundled wheels and model files, installs into a project-local runtime, and replays 27 synthetic calls. It publishes 24 final reports, including two CPU-transcribed recordings, then opens the **Review queue** at [localhost port 8765](http://127.0.0.1:8765/queue). Three handoff branches remain open by design. The terminal prints the actual URL. Use `--port 0` if 8765 is busy, `--no-browser` if you want to open the printed URL yourself, and Ctrl+C to stop the reviewer.

The ZIP includes the pinned CPU models, Windows wheels, sample transcripts and WAVs, the Fineract schedule snapshot, and all verification evidence. With a source checkout, the same command downloads the pinned assets on the first run. Set `--assets PATH` to use an external directory containing `wheelhouse` and `models`. Later runs reuse the verified local setup and the sample journal at `.audit/submission-sample.sqlite3`. Use a fresh `--db` to rehearse without saved assessments from an earlier run.

A fresh offline extraction reached the prepared queue in 81.3 seconds on the reference Intel Core i5-1240P. The measurement included installing the bundled runtime, verifying the weights, and processing the sample. [Measured results](SUBMISSION.md#measured-results)

From the queue, open **Mixed request** to hear the interrupted recording from its disputed turn. Save an assessment and reopen the case. The sample links open a new cross-language call, a Hindi recording, delayed evidence and the rejected handoff. Use **Release comparison** and **Observed trends** to inspect the seeded releases. [Submission report](SUBMISSION.md)

To rebuild the Windows release from this repository, run `python -m release.build` with Git and the same Python version. The builder writes the ZIP and its SHA-256 sidecar under `.audit/submission`. [Asset sources and notices](#asset-sources-and-notices)

## Open the reviewer workspace

```sh
python -m src workspace
```

The workspace opens the **Review queue** and seeds synthetic cases, matched release replays and observed calls. In the queue, open **Mixed request** to review the recording from its disputed turn or **Pending verification** for a transcript-only case. The audio example uses the provisioned CPU recognizer. Save an assessment and reopen the case to see it alongside the original automated finding.

Use **Release comparison** to select two releases and a policy. Use **Observed trends** to filter completed calls by release and UTC dates. With both dates supplied, the language mix includes the change from the preceding window of the same length. To add a matched fixture yourself, replay each release into the same database using `demo --scenario`, a distinct `--release` and the same `--pair` label and seed.

## Open a final review

```sh
python -m src review --example transcript
```

Final review rechecks the complete conversation against the effective records. Open **Final review** from a completed call to see the policy outcomes, links to the original live alerts, and the observed handoff. Reports allow 500 ms for evidence after completion. Late evidence can publish a new revision and preserve the existing review case.

For recorded review, provision the CPU runtime through the sample command and run `python -m src review --example dropout` or `--example clean`. Both use the same live call and link its original transfer. To attach a WAV to an existing completed call, use `python -m src review --call CALL_ID --recording PATH --channels agent,borrower` against the same journal. Recordings use 16 kHz, 16-bit PCM WAV. Declare the channel order for stereo or pass `--channels unknown` for mono. To retry failed recognition, use `python -m src review --call CALL_ID --retry-audio --db PATH`.

Hindi recordings are transcribed in Devanagari using IndicConformer. On mixed English–Hindi calls, the recognizer selects a decoder for each stretch of speech on each channel. The final report checks spoken Hindi amounts and dates against the installment record and retains the original words for review. Use `python -m src review --call CALL_ID --retranscribe-audio --db PATH` to refresh an existing case. Its earlier report and original audio remain available. [Recorded-call accuracy data](docs/verification/recorded-accuracy-data.json.gz)

## Review the human handoff

```sh
python -m src handoff
```

The browser opens the delayed-answer example. Under **Handoff examples**, choose any of the six outcomes to compare the same OTP request. **Human handoff** links the request to the observed pause, queue, offer, response and eventual outcome. The unavailable/wait example holds the borrower in the queue. The two accepted offers each create one callback. The simulation runs locally without telephony credentials.

## Review a live call

```sh
python -m src live
```

The browser opens on “Which code did you receive?” with an ambiguity flag. Press Enter in the terminal to deliver the Hindi clarification. The simulator pauses the voice agent and starts one transfer. Continue pressing Enter to observe queue entry, suppression of a scheduled agent turn, the operator's answer and call completion. Ctrl+C stops the server. Restarting resumes from the last consumed input, including a suppressed turn. Choose an unused `--seed` or `--db` path to watch it from the beginning again.

Use `python -m src live --handoff rejected-accept` to step through the rejected transfer and immediate callback offer. The other handoff choices are `answered`, `unavailable-accept`, `unavailable-wait`, `rejected-decline` and `rejected-silence`. Use `--conversation roman-warning` for the safe ending in Romanized Hindi. Use `python -m src live --scenario b --verification delayed --loan delayed` to step through a disclosure and a date mismatch while records arrive.

## Run the original transcript demo

From the repository root with CPython 3.12.0 installed, run

```sh
python -m src
```

The command opens the sample report on loopback at port 8765. The terminal prints its direct URL. Press Ctrl+C to stop. The transcript sample uses Python and its bundled SQLite library. Recorded review uses separately provisioned CPU dependencies. Cold-start timing assumes Python and a browser are already installed.

The sample opens the original three-turn report, completed at 7.2 simulated seconds, with links to six handoff replays. The seed selects the identity of each replay and defaults to 42. Run the same command again to inspect the same reports. The journal lives in `.audit/demo.sqlite3`. For a fresh independent run, pass an unused database path with `--db`. Use `--no-browser` to open the printed URL yourself and `--port 0` to choose an available port.

## Run checks and measurements

| Command | Current scope |
|---|---|
| `python -m tests.run_regression` | Full regression suite, including the function inventory, CPU transcription, and browser checks. Any failure, error, or skip returns a failing exit status. Run from the project root after sample setup with Chrome, Chromium, or Edge installed. |
| `python -m unittest discover -v` | Core suite, including reviewer HTTP and simulated recognizer failures. |
| `python -m src evaluate` | Check the original sample, 36 evidence variants, 27 labeled multilingual calls and six handoff traces. Each handoff is delivered twice. A discrepancy returns a failing exit status. |
| `python -m src qualify --db .audit/qualification.sqlite3 --output .audit/qualification.json` | Measure English, Hindi and mixed held-out calls against independently authored labels, using the pinned CPU recognizer. |
| `python -m src contracts` | Inspect two scripted decision revisions, their linked evidence and the exact history available to each. Repeating the command reuses the same journal. |
| `python -m src benchmark` | Time one fresh sample replay from fixture loading through report assembly with a monotonic clock. |
| `python -m src traffic --profile window --db .audit/traffic-window.sqlite3 --output .audit/traffic-window.json` | Offer calls on a wall-clock schedule, poll the reviewer, and measure alert latency and final-report queues. |

Evaluation and benchmark modes use disposable databases and accept `--seed`. The qualification suite uses the fixed manifest seed and keeps the call journal for browser review. Pass `--fixture` and `--condition` to reproduce one replay. The JSON includes individual errors and call IDs. Qualification exits with an error if a recording job fails to run. Policy misses and referrals are measured results. [Held-out fixtures](fixtures/heldout/conversations-v1.json)

The cumulative tests use loopback HTTP and a locally installed Chromium-based browser for the refresh and reconnect check. Set `YUBI_CHROMIUM` to the executable if Chrome, Chromium or Edge is installed outside a detected location.

The traffic benchmark uses a fresh journal for each run and the same pinned CPU audio setup as final review. The results include late and missing alerts, SQLite transaction timings, per-path final report times, and unfinished work at cutoff. [Release evidence archive](docs/verification/shipped-run-data.json.gz)

### Reproduce the release checks

From the repository root, run the profiles sequentially after provisioning the packaged runtime. Pick a fresh output directory for each set of runs.

```powershell
$results = '.audit/final-release-check'
New-Item -ItemType Directory -Path $results
foreach ($name in 'baseline', 'window', 'repeat', 'burst', 'burst-repeat', 'stress') {
    $profile = if ($name -eq 'burst-repeat') { 'burst' } else { $name }
    $drain = if ($name -eq 'stress') { 55 } else { 125 }
    python -m src traffic --profile $profile --seed 7021 --drain-seconds $drain --db "$results/$name.db" --output "$results/$name.json"
    if ($LASTEXITCODE) { throw "Traffic replay failed for $name" }
}
python -m src qualify --db "$results/qualification.db" --output "$results/qualification.json"
python -m tests.score_fresh_recordings
python -m tests.run_regression
```

Use expected alerts as the denominator for the 95% within-one-second gate. Check both steady rates and each interval with expected alerts in the two burst trials. The stress profile measures overload. The two calling-window runs verify the transcript and recording report deadlines independently. The compressed evidence archive contains the per-alert timings, queues, recording scores and package measurements under `final_release`.

## Inspect the repayment fixtures

Run `python -m src demo --scenario b --verification absent --loan delayed` to open the date-only mismatch in the browser. Run `python -m src evaluate --scenario b --verification absent --loan delayed` to inspect the expected alert turns and final policy labels for that delivery pair. [Fineract schedule snapshot](fixtures/sources/fineract-schedule-v1.json)

## Follow a call through the code

The [sample launcher](src/submission_sample.py) replays the fixtures through [ingestion](src/ingestion.py) and the [local handoff simulator](src/simulator.py). The [SQLite journal](src/storage.py) preserves receipt time, effective evidence time and the live decision prefix. The [final worker](src/final_worker.py) waits for late evidence, transcribes available audio, and publishes a versioned report and any review referrals. The [reviewer](src/reviewer.py) reads the journal and keeps human assessments linked to the evidence revision.

The regression test resolves every application function to a named test and its verified behavior. [Function inventory](tests/function-inventory.tsv) · [Automated checks](tests/)

## Asset sources and notices

- Whisper Tiny comes from OpenAI’s Whisper model in the CTranslate2 format published by Systran. [Pinned model](https://huggingface.co/Systran/faster-whisper-tiny/tree/d90ca5fe260221311c53c58e660288d3deb8d356) · [License notice](release/LICENSE-whisper.txt)
- The Hindi CPU recognizer uses AI4Bharat IndicConformer in the int8 CTC export published by daxpatel235. [Pinned model](https://huggingface.co/daxpatel235/sherpa-onnx-indicconformer-hi-ctc-int8/tree/a8ffc1367991f55519533c4f83f5bc383a7a35a4) · [License notice](release/LICENSE-indicconformer.txt)
- The pinned PyPI wheels carry their upstream metadata. [Versions](requirements-audio.txt) · [Windows wheel hashes](release/wheels-win-x64-py312.sha256)
- The synthetic WAVs use Kokoro for English and Piper for Hindi. The Hindi voice metadata credits PravalX and lists the training data as CC BY-NC-SA 4.0. [Kokoro models](https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.1) · [Piper voices and model cards](https://huggingface.co/rhasspy/piper-voices/tree/b710b0ba0740da88dc36e1ab8fa6b310d43a3a48/hi/hi_IN)
