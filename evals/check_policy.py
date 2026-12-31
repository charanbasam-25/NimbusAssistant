"""Check both locked policy sets without writing evaluation reports."""

from pathlib import Path

from run_policy_rules import evaluate, load_cases

POLICY = Path(__file__).resolve().parent / "datasets/wix/policy"


def main():
    for name, minimum, total in (("dev-v1.3", 117, 117), ("check-v1", 23, 24)):
        cases, _ = load_cases(POLICY / f"{name}.yaml")
        result = evaluate(cases)
        correct = result["correct"]
        print(f"Policy {name}: {correct}/{result['cases']} (required {minimum}/{total})")
        if result["cases"] != total or correct < minimum:
            raise SystemExit(f"Policy gate failed for {name}")


if __name__ == "__main__":
    main()
