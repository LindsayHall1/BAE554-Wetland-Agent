
import math
import json
import argparse


def calculate_tss(influent, effluent, target):

    # Validate the inputs
    if not all(math.isfinite(x) for x in
               [influent, effluent, target]):
        return {"error": "Inputs must be finite numbers.",
                "human_review": True}

    if influent <= 0:
        return {"error": "Influent TSS must be positive.",
                "human_review": True}

    if effluent < 0:
        return {"error": "Effluent TSS cannot be negative.",
                "human_review": True}

    if target < 0 or target > 100:
        return {"error": "Target must be between 0 and 100%.",
                "human_review": True}

    # Calculate TSS removal efficiency
    removal = ((influent - effluent) / influent) * 100

    # Compare removal efficiency to target
    if effluent > influent:
        status = "Negative removal"
        human_review = True

    elif removal >= target:
        status = "Target met"
        human_review = False

    else:
        status = "Below target"
        human_review = False

    # Return the results
    return {
        "influent_tss": influent,
        "effluent_tss": effluent,
        "removal_efficiency": round(removal, 2),
        "target_efficiency": target,
        "status": status,
        "human_review": human_review
    }


# Allow the script to be run from the terminal
if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("influent", type=float)
    parser.add_argument("effluent", type=float)
    parser.add_argument("target", type=float)
    args = parser.parse_args()

    result = calculate_tss(
        args.influent, args.effluent, args.target
    )

    print(json.dumps(result, indent=2))
