# LinkedIn / X post drafts

For Sandeep to publish. Each post tags **Google Cloud, YourStory, Hack2skill** and **#BuildwithGemini**:

- **LinkedIn:** type @ and pick the pages Google Cloud, YourStory and Hack2skill.
- **X:** @googlecloud @YourStoryCo @Hack2skill.

Replace `[video]` and `[repo]`. In post 3, use the numbers from `eval/results/REPORT.md` after `make eval-live`. Don't post mock numbers as Gemini results.

## 1. Launch

**LinkedIn**

> Machines break. The fix is usually written down somewhere: an English manual, a ticket from last year, or a senior's WhatsApp message in Hinglish. The technician has greasy hands and a loud floor around them.
>
> I built **Kaam-Saathi** for the Build with Google Gemini hackathon with @Google Cloud, @YourStory and @Hack2skill. It's a voice-to-voice agent for maintenance technicians in Indian MSME factories:
> 🔧 Speak in Hindi, Telugu, Tamil, English or any mix. It answers in your language.
> 📚 Answers come from the plant's manuals, SOPs, tickets, wiki and team chats, each one cited.
> 🦺 Lock-out/tag-out steps come before any repair step.
> ✅ It checks spares and creates work orders by voice, with a read-back, a spoken "haan", approval for costly parts, and undo.
> 📷 Send a photo of the error display: it reads the machine and the code, and checks with you before it searches.
> 🖥️ Engineers ask the same knowledge about fault trends and spares through Kaam-Saathi Desk, built with ADK, deployed on Vertex AI Agent Engine, ready to register in Gemini Enterprise.
>
> Built on the Gemini Live API with function calling, running on Cloud Run.
> Demo: [video] · Code: [repo]
> #BuildwithGemini #GeminiLiveAPI #Manufacturing #MSME

**X**

> Built Kaam-Saathi for #BuildwithGemini: a voice agent for factory maintenance. Speak Hinglish, Tenglish or Tanglish on a loud floor. It answers from the plant's own manuals, tickets and chats, safety steps first, then raises the work order by voice. @googlecloud @YourStoryCo @Hack2skill [video]

## 2. How it handles noise and code-switching

**LinkedIn**

> "Line 3 pump E-42 de raha hai, vibration bhi." Real technicians don't speak one language at a time, and they don't work in quiet rooms.
>
> For Kaam-Saathi (#BuildwithGemini, with @Google Cloud, @YourStory and @Hack2skill), the reviewers asked us to prove three things: cross-language retrieval under floor noise, Telugu/Tamil/Hindi code-switching, and real MTTR savings. Here is how we tested them:
> 🎧 A synthetic factory-noise track (motor hum, compressor hiss, impacts) mixed at 20, 10, 5 and 0 dB SNR. We used SNR instead of "85 dB" because recognition depends on how loud your voice is compared with the noise at the mic, not on a meter reading.
> 🗣️ A code-switched query set in native and Roman script, including questions whose answer exists only in a Telugu or Tamil wiki.
> ⏱️ 15 end-to-end scenarios, timed from the first question to a cited fix and a confirmed work order.
>
> One thing testing changed: the agent once claimed an answer to a question no document covers. Now it says "not in our sources" and offers to call a senior.
> [repo]

**X**

> How do you test a voice agent for a factory floor? Synthetic factory noise at 20 to 0 dB SNR, code-switched Hindi, Telugu and Tamil queries, and 15 timed end-to-end scenarios. Kaam-Saathi says "not in our sources" instead of guessing. #BuildwithGemini @googlecloud @YourStoryCo @Hack2skill [repo]

## 3. Results (fill in after `make eval-live`)

**LinkedIn**

> Kaam-Saathi results, measured with Gemini and not typed by hand (#BuildwithGemini, @Google Cloud, @YourStory, @Hack2skill):
> 📈 Cross-language retrieval hit@3: [x]% (Hindi [x]%, Telugu [x]%, Tamil [x]%)
> 🎧 At 5 dB SNR factory noise: transcript WER [x]%, retrieval hit@3 [x]%
> ✅ [x]/15 end-to-end scenarios completed, [x]% with correct citations
> ⚡ Median reply latency [x] ms (p90 [x] ms)
> ⏱️ Estimated time to a cited fix: [x] min vs a [x]-minute manual baseline. A pilot protocol measures real MTTR next.
>
> Every number comes from the evaluation report in the repo. The query set still needs native-speaker review, and we say so.
> [video] · [repo]

**X**

> Kaam-Saathi, measured: [x]% cross-language hit@3, [x]/15 voice scenarios done end to end, [x] ms median reply latency, all from the repo's evaluation report. #BuildwithGemini @googlecloud @YourStoryCo @Hack2skill [repo]
