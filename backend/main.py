"""Entry point: wires the churn-analysis pipeline together.

    loader -> cleaner -> features -> analyzer -> report

Run with `python main.py --help` for options.
"""
import argparse
import logging
import os
import sys
import traceback

from app.engine import analyzer, cleaner, data_loader, features, report
from app.engine.errors import PipelineInputError


def configure_logging(output_dir):
    """Console gets clean progress/warning lines; output/run.log gets
    everything, including full tracebacks for unexpected errors."""
    os.makedirs(output_dir, exist_ok=True)
    logger = logging.getLogger("churn_analyzer")
    logger.setLevel(logging.DEBUG)
    logger.handlers.clear()

    console = logging.StreamHandler()
    console.setLevel(logging.INFO)
    console.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))

    file_handler = logging.FileHandler(os.path.join(output_dir, "run.log"), mode="a", encoding="utf-8")
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))

    logger.addHandler(console)
    logger.addHandler(file_handler)
    return logger


def build_arg_parser():
    parser = argparse.ArgumentParser(
        prog="main.py",
        description="Identify customers at risk of churning from raw customer/transaction CSVs "
        "and export an Excel report with charts.",
    )
    parser.add_argument(
        "--input", default="data/raw",
        help="Folder containing customers.csv and transactions.csv (default: data/raw)",
    )
    parser.add_argument(
        "--output", default="output",
        help="Folder to write at_risk_customers.xlsx, charts/, and run.log into (default: output)",
    )
    parser.add_argument(
        "--analysis-date", default=None,
        help="Date (YYYY-MM-DD) to measure recency/tenure/trends from (default: today)",
    )
    return parser


def main(argv=None):
    args = build_arg_parser().parse_args(argv)
    logger = configure_logging(args.output)

    try:
        customers, transactions = data_loader.load_data(args.input)
        data_loader.quality_report(customers, transactions)

        clean_customers, clean_transactions, _ = cleaner.clean(customers, transactions)
        os.makedirs("data/processed", exist_ok=True)
        clean_customers.to_csv(os.path.join("data", "processed", "cleaned_customers.csv"), index=False)
        clean_transactions.to_csv(os.path.join("data", "processed", "cleaned_transactions.csv"), index=False)

        feature_table = features.build_features(clean_customers, clean_transactions, analysis_date=args.analysis_date)
        scored = analyzer.score_risk(feature_table)

        path = report.export(scored, clean_transactions, args.output, analysis_date=args.analysis_date)
        logger.info("Report written to %s", path)
    except PipelineInputError as e:
        logger.error(str(e))
        sys.exit(1)
    except Exception:
        logger.error("An unexpected error occurred. See %s for full details.", os.path.join(args.output, "run.log"))
        logger.debug(traceback.format_exc())
        sys.exit(1)


if __name__ == "__main__":
    main()
