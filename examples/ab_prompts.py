"""Compare two prompts and stop early. Uses a fake model so it runs without an API key.

Replace fake_llm with your own call (OpenAI, Anthropic, Ollama, an agent, a RAG pipeline...).
"""
import random

from evalstop import compare


def fake_llm(prompt: str, question: dict) -> str:
    skill = 0.85 if "step by step" in prompt else 0.65
    lucky = random.Random(f"{prompt}{question['id']}").random() < skill
    return question["answer"] if lucky else "wrong"


def grader(prompt):
    return lambda question: fake_llm(prompt, question) == question["answer"]


questions = [{"id": i, "answer": str(i * 2)} for i in range(1000)]
result = compare(questions, grader("Answer."), grader("Think step by step, then answer."), margin=0.05, workers=4)
print(result.verdict, f"after {result.used} of {len(questions)} questions")
