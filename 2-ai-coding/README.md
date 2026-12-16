# AI Coding: code written by AI, one bug found, the fix

## 1. Code written by AI
The AI wrote the Groq client used by my mini-project (`bug-report-deduplicator/core.py`):

```python
DEFAULT_MODEL = "llama-3.3-70b-versatile"

resp = self.client.chat.completions.create(
    model=self.model,
    messages=messages,
    temperature=0,
    max_tokens=500,
    response_format={"type": "json_object"},
)
```

## 2. The bug I found
When I ran the app on my computer, the AI step stopped with this message in the app:

> AI error: Groq API error 404 ... 'The model `llama-3.3-70b-versatile` does not exist or you do not have access to it.' ... 'code': 'model_not_found'

The code looked correct and the API key was accepted, but every AI call failed because the model name the AI chose was no longer available on my Groq account.

## 3. How I found it
1. An earlier error ("Groq rejected the API key") disappeared after I fixed my `.env` file, so the key was no longer the problem.
2. The new message said `model_not_found`, which pointed at the model name, not my code.
3. I asked Groq which models my account can use:
   ```
   python -c "from dotenv import load_dotenv; load_dotenv(); from groq import Groq; print([m.id for m in Groq().models.list().data])"
   ```
   `llama-3.3-70b-versatile` was not in the list. `openai/gpt-oss-20b` was.

## 4. The fix
```python
DEFAULT_MODEL = "openai/gpt-oss-20b"
...
    max_tokens=1500,   # was 500
```
- I changed the default model to one from my account's list.
- I raised `max_tokens` from 500 to 1500 as a precaution. This model is a reasoning model, and reasoning models spend some of the token limit on thinking, so a low limit can cut the answer short. I did not see this fail; I changed it to avoid the risk.

After the change the app ran the full duplicate check on the sample CSV.

## 5. What I learned
Model names change over time, so an AI-written model name should be checked against the provider's live model list. A working API key does not mean the model name is valid.

## Extra problem (deployment)
My first Streamlit Cloud deploy failed with "Error installing requirements". The log showed the installer breaking at my folder name `bug-report-deduplicator (1)`, because of the space and brackets. I renamed the folder so the path had no spaces or brackets and the deploy worked.
