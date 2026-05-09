@echo off
py -3 agpt_runner.py run --target-folder "%~1" --prompt-file "%~dp0chatgpt_prompt_template.txt" --instruction "%~2" --downloads-dir "%USERPROFILE%\Downloads" --wait-seconds 180 --skip-reupload-if-same --recursive
