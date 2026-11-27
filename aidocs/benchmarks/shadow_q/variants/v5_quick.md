- `>q` — **Help me decide what to do now** ("help me decide", "what should I
  do?", "what do I answer?", "explain it simply and help me decide") — the
  quick answer, in **every** state the followed agent can be in, not only
  when it is asking a question. Any ask for decision help that does not
  explicitly ask for a comparison is `>q`. `>qd` below is the full
  comparison. Both follow these steps:
  1. **Capture the screen again first.** Run Step 1 and re-read `--phase`, even
     if you captured recently.
  2. **Gather whatever context the decision needs** — you are not limited to
     the followed agent's captured output.
  3. **Work out the choices.** A question on screen: the options it offers.
     **No question on screen** (still working, stuck or erroring, a plan
     waiting for approval, finished): the realistic next moves — wait,
     approve the plan, answer, interrupt or redirect the agent, or ask for a
     deeper shadow capability such as `>d`, `>pc` or `>i`. A deeper
     capability is **offered by its shortcode, never started on your own**;
     the user asks for it.
  4. **Write the answer** for the code that was asked.
  5. Remind the user that whatever they decide, they type it into the followed
     agent themselves — you do not.

  **The `>q` answer is short** and has no pros and cons lists. The user wants
  it in this order:
  - first, before any recommendation, what is being decided and why it
    matters, in one or two sentences of simple words;
  - then, when the followed agent recommends an option, which one and its
    reason;
  - last, your recommendation, with a short reason tied to this task. When it
    differs from the followed agent's, say why its reason does not hold here.
