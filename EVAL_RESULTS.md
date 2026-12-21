# Report card on the 20 test W-2s

Synthetic W-2s in five payroll layouts, read by real open-weight models: Qwen3.5 4B and Qwen3 8B running locally through Ollama, and gpt-oss-20b on Groq's free tier. Their answers are saved in runs/. Mistakes are counted against testset/answers.json.

| Model | How figures are chosen for a person | Figures | Misread | Misreads caught | Sent to a person | Correct but sent anyway |
|---|---|---|---|---|---|---|
| openai_gpt_oss_20b | All checks | 217 | 7 | 7 of 7 | 71 (33%) | 64 |
| openai_gpt_oss_20b | Without track record | 217 | 7 | 7 of 7 | 30 (14%) | 23 |
| openai_gpt_oss_20b | Confidence only | 217 | 7 | 0 of 7 | 0 (0%) | 0 |
| qwen3.5_4b | All checks | 224 | 19 | 19 of 19 | 81 (36%) | 62 |
| qwen3.5_4b | Without track record | 224 | 19 | 19 of 19 | 41 (18%) | 22 |
| qwen3.5_4b | Confidence only | 224 | 19 | 0 of 19 | 0 (0%) | 0 |
| qwen3_8b | All checks | 225 | 33 | 33 of 33 | 96 (43%) | 63 |
| qwen3_8b | Without track record | 225 | 33 | 33 of 33 | 61 (27%) | 28 |
| qwen3_8b | Confidence only | 225 | 33 | 0 of 33 | 0 (0%) | 0 |

## openai_gpt_oss_20b
- Average time per W-2: 1 seconds
- W-2s with no usable answer (all sent to a person): 0
- Misreads caught, by check: quote 7, rules 6, track 7
- Misreads the checks missed: none
- Box 12 lines the model left out that the page check found: 4
- Box 12 lines the model left out that nothing found: none

## qwen3.5_4b
- Average time per W-2: 58 seconds
- W-2s with no usable answer (all sent to a person): 0
- Misreads caught, by check: quote 18, rules 7, track 13
- Misreads the checks missed: none
- Box 12 lines the model left out that the page check found: 9
- Box 12 lines the model left out that nothing found: none

## qwen3_8b
- Average time per W-2: 52 seconds
- W-2s with no usable answer (all sent to a person): 0
- Misreads caught, by check: quote 21, rules 18, track 13
- Misreads the checks missed: none
- Box 12 lines the model left out that the page check found: 11
- Box 12 lines the model left out that nothing found: none
