# Local 8-bit Qwen on Apple M5

Training completed on 15 December 2026. Double-click `run_mac.command` in the project to run the trained app. Open http://127.0.0.1:7860 if the browser does not open automatically. Choose a database, type a question, select **Generate SQL**, review the SQL, and select **Run SQL**. For the default question the trained model generated a count of department heads older than 56 and SQLite returned **5**.

## Matched internal validation

The two runs used the same 100 questions from 18 databases held out of training, the same 8-bit model revision, full schemas and greedy decoding. The metric measures agreement with reference SQL on the supplied SQLite database.

| Outcome | Base | With LoRA |
|---|---:|---:|
| Correct result | 51 | 54 |
| Executed with a different result | 25 | 29 |
| Execution errors | 24 | 17 |
| Of those errors, missing column | 24 | 16 |

The adapter fixed 11 answers and lost 8 previously correct answers. This sample shows a net gain of three matches. It is too small to establish an improvement across Spider. The 1,034 official dev questions remain reserved for a final evaluation.

## Training details

The pilot used 500 distinct examples from the 5,970-example fitting split. The sampler skipped 42 examples longer than 1,024 tokens while filling the pilot. The run used a frozen 8-bit MLX Qwen2.5-Coder-1.5B-Instruct base and 311,296 trainable LoRA parameters. AdamW updated the adapter 125 times. The run lasted 594 seconds with peak MLX allocation of 3.17 GB. Mean answer-token loss on a separate check of 16 internal validation examples fell from 0.339 to 0.166. The 16 examples can overlap the 100-question comparison.

The local launcher uses `models/qwen-mac-8bit` with `models/mac-8bit-pilot`. The adapter ZIP is a backup of the learned weights, configuration and training log. It requires the matching base. The loader verifies the adapter checksum and checks the loaded weights against the saved tensors. All 28 project tests passed offline. The app generated and executed SQL on the trained model through the local Gradio interface.

To repeat training or use all eligible examples, see the local training section in README.md. The earlier 4-bit attempt stopped before producing an adapter. Its intermediate files are outside the project.
