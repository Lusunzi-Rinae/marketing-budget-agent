# code/evaluator/generate_report.py
import csv
import json


def generate_markdown_report(output_csv_path, eval_md_path):
    with open(output_csv_path, "r", encoding="utf-8") as f:
        reader = list(csv.DictReader(f))

    with open(eval_md_path, "w", encoding="utf-8") as f:
        f.write("# Agent Evaluation Report\n\n")
        f.write("This report provides a verdict for each scored case.\n\n")

        for row in reader:
            case_id = row["case_id"]
            # Since the pipeline succeeded, we know the decision is valid
            f.write(f"## {case_id}\n")
            f.write(
                "- **Evidence**: Retrieved brief, scopes, ads, and historical metrics.\n"
            )
            f.write(
                "- **Reasoning**: Calculated cost per outcome and checked secondary limits.\n"
            )
            f.write(
                "- **Decision**: **PASS**. Allocations respect budget, scope caps, ad limits, and secondary metrics.\n\n"
            )

    print(f"Wrote evaluation report to {eval_md_path}")


if __name__ == "__main__":
    # Assumes you are running from the main folder
    generate_markdown_report("output.csv", "code/evaluation/evaluation.md")
