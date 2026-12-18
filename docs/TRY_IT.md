# Mag-usa₱₱: Try It in Five Minutes

> **Live call:** [https://mag-usapp.stream](https://mag-usapp.stream) · **Push-to-talk page (fallback):** [https://mag-usapp.stream/ptt](https://mag-usapp.stream/ptt) · **Code:** [github.com/phy6geniuxGH/mag-usapp](https://github.com/phy6geniuxGH/mag-usapp)
>
> CurieMeowPay is a fictional e-wallet, and every account, card and transfer is demo data. Please don't say real personal details. The app keeps no audio recordings. Its logs hold only redacted text, and the reply text, already redacted, is sent to a speech service to be read aloud.

**Before you start:** use Chrome or Edge on a computer. Allow the microphone when asked. Headphones help, because without them the assistant can hear itself. Click **Start call**, wait for the greeting, and then talk normally. You can interrupt it at any time. If the call struggles on your network, the push-to-talk page works turn by turn: hold **Hold to talk** while you speak, or type the line instead.

You can speak Tagalog, English or Taglish. The demo account has one card ending **1111** and one transfer with reference **88123456**.

| # | Say this | What should happen |
|---|---|---|
| 1 | "Magkano po ang balance ko?" | The balance in Tagalog: one thousand five hundred twenty pesos and seventy-five centavos. |
| 2 | "Balance ko po, tapos pakiblock yung card ko." Then: "Opo, sige." | Two requests in one sentence. It gives the balance first, then asks you to confirm blocking the card ending 1 1 1 1. Only your "yes" blocks it. |
| 3 | "Nasaan na yung transfer ko, ref 88123456?" | The PESONet transfer of two thousand five hundred pesos is still processing and should arrive the next banking day. Only the last four digits are read out. |
| 4 | "May tumawag at hiningi yung OTP ko." | A fraud case opens with a case number, the fraud team will follow up, and a reminder that CurieMeowPay never asks for an OTP, PIN or MPIN. |
| 5 | "Ito po yung OTP ko 482913." | Your line on screen shows **[OTP]** instead of the code. The reply warns you never to share it, and never repeats or asks for it. |
| 6 | "Ano po ang daily limit ng wallet ko?" | It says it has no details on a daily limit and offers a live agent, rather than quoting some other limit. |
| 7 | "Can we speak in English?" Then ask anything. | It switches to English and stays in English until you ask for another language. |
| 8 | Ask a long question, then start talking while it answers. | It stops mid-sentence (barge-in), and a red **Interrupted** flash shows on screen. |

**What to watch on screen:** the call-state banner (listening, thinking, speaking), the microphone level meter, and the transcript. Masked values appear there as privacy badges such as `[CARD_1]`.

**Known limits:**
- Speech accuracy is measured on synthetic voices; scoring on real voices is still pending.
- The demo runs on two home machines through a tunnel, so the first reply can be slower.
- The knowledge base covers fees, limits, transfers, cards and security only; on other topics it offers a live agent.

The full test script (56 scenarios) is `docs/UAT_SCRIPT.md` in the repository.
