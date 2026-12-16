# Reflection

## What AI did well
- It wrote a working first version of the whole app (Streamlit screens, pandas logic, Groq calls) and the unit tests quickly, which let me spend my time on running, testing and fixing instead of typing boilerplate.
- It explained errors step by step when I pasted screenshots and logs, and it gave me exact commands to try.
- It helped me design the module rule so it was enforced at three points in Python, not left to the AI.

## Where it failed
- It chose a model name that was no longer available on my account, so every AI call returned a 404 until I listed my models and picked another.
- Its code worked on its own setup, but real-world things I had to handle myself: folder paths with spaces and brackets broke the cloud deploy, and a `.env` file in the wrong folder was not read.
- I could not rely on its test results alone. The offline tests used a fake AI, so they could not tell me how the real model behaves; I had to run live tests and read the failures myself.

## What I learned
- Check AI-written details (model names, library versions, file paths) against live sources before trusting them.
- Never put an API key in a file that goes to GitHub. I caught myself putting a key into the example file, revoked it and created a new one.
- Keep folder names simple (no spaces or brackets) before deploying.
- A prompt change has to be tested on the same cases before and after, and I should report the result even if it does not help.

## What I will do differently
- Make a repo with simple names from the start and commit in small steps.
- Test the real AI call early, not at the end.
- Verify every AI answer I submit and write down what I checked.

_(Edit this in your own words before submitting: keep what is true for you and change anything that is not.)_
