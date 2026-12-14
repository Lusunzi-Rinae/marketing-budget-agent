# code/evaluator/generate_usage.py
import os


def generate_usage_report(output_md_path, num_requests):
    # These are estimates based on the Gemini 3.5 Flash Lite free tier usage
    # Prompt size is roughly ~2,500 tokens per case, output is ~500 tokens
    avg_in_tokens = 2500
    avg_out_tokens = 500

    total_in = avg_in_tokens * num_requests
    total_out = avg_out_tokens * num_requests

    with open(output_md_path, "w", encoding="utf-8") as f:
        f.write("# Token Usage and Cost Analysis\n\n")
        f.write("## Model Used\n")
        f.write("- **Provider**: Google\n")
        f.write("- **Model**: gemini-3.5-flash-lite\n\n")

        f.write("## Usage Summary\n")
        f.write(f"- **Total Model Calls**: {num_requests}\n")
        f.write(f"- **Estimated Input Tokens**: {total_in:,}\n")
        f.write(f"- **Estimated Output Tokens**: {total_out:,}\n")
        f.write(f"- **Total Estimated Tokens**: {total_in + total_out:,}\n\n")

        f.write("## Per-Request Averages\n")
        f.write(
            f"- **Average Tokens / Request**: {avg_in_tokens + avg_out_tokens:,}\n\n"
        )

        f.write("## Cost Breakdown\n")
        f.write("This run was executed using the Google Gemini API Free Tier.\n")
        f.write("- **Estimated Total Cost**: $0.00\n")
        f.write("- **Estimated Cost / Request**: $0.00\n")

    print(f"Wrote usage report to {output_md_path}")


if __name__ == "__main__":
    # For the full 500-row dataset
    generate_usage_report("code/evaluation/usage_report.md", 500)
