# Your next step: Google Colab GPU

The local preparation is complete when the accompanying STATUS report says checks passed. No paid API key is required. Colab GPU availability and runtime duration are controlled by Google; training time has not been measured.

1. Open https://colab.research.google.com and choose **Upload notebook**. Upload `notebooks/01_qlora_colab.ipynb` from this project (a copy is also supplied in this chat's outputs).
2. In Google Drive, create a folder named **text-to-sql-lora**. Upload `artifacts/text-to-sql-colab.zip` into it. The ZIP includes the new code, prepared splits and databases needed for validation/final comparison. It excludes your virtual environment, practice files and unused test files.
3. In Colab select **Runtime → Change runtime type → T4 GPU** (or another NVIDIA GPU), then save. A CPU runtime will stop at the GPU check.
4. Run notebook cells in order. Approve Drive access when Google asks. Installation creates a clean Python 3.12 environment and installs the pinned CUDA build, keeping Colab’s existing libraries separate; if Colab requests a runtime restart, restart and rerun from the top (Drive and extraction are safe to repeat).
5. The first model run computes base-model predictions on the fixed 100-question internal validation sample. Do not interpret this small sample as full Spider performance.
6. Run the **two-step smoke training** cell. If it fails, stop and send the full error. Do not continue to the full run. A timestamped directory prevents accidental overwrites.
7. Run **full one-epoch QLoRA training**. This is the actual GPU-dependent step. Training uses the internal fitting split and selects a checkpoint using internal validation loss, never official dev. Do not close the runtime while it is running.
8. Run the adapter evaluation cell. It uses the same 100 questions and 4-bit base settings as the notebook baseline. The comparison cell checks IDs and settings and shows the measured results, whether better or worse.
9. Run the save cell immediately. It copies the adapter and reports to your Drive under a timestamped run folder, then downloads an adapter ZIP. Keep `run.json` with the weights. In Drive, open the printed `run-...` folder and download the two `baseline-validation-...json` and `adapter-validation-...json` reports as well. Check that the ZIP contains `adapter_config.json` and `adapter_model.safetensors`.
10. Return the adapter ZIP and reports here for final integration. To try it yourself, extract the ZIP into `~/Documents/text-to-sql-lora/models/`; it contains a top-level `qwen-sql-adapter/` folder. Then run `python -m text2sql.cli ui --adapter models/qwen-sql-adapter` in the activated project environment.

The final official-dev cell is disabled by default. Enable it only after all model/prompt/pruning choices are frozen. It evaluates both base and adapter on the entire official dev set and saves separate reports. It can take much longer than the 100-question internal check.

If the GPU runs out of memory, restart the runtime to clear memory, set MAX_LENGTH=1024 in the full-run cell and use a new run directory. This drops more long training examples, which is recorded. Keep the baseline and adapter inference prompts/settings matched. Do not claim a completed run if only the smoke cell finished.
