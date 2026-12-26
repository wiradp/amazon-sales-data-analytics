"""Amazon India product listings: discount vs rating (descriptive analysis).

Script version of amazon_analysis.ipynb. Run:  python amazon_analysis.py
Input : data/amazon.csv (download from Kaggle, CC BY-NC-SA 4.0; not included in the repo)
Output: tables in the terminal, two charts and metrics.json in output/
"""
import json
import logging
import sys
from dataclasses import dataclass
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # save charts to files, no window needed
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

logging.basicConfig(level=logging.INFO, format="%(levelname)s | %(message)s", stream=sys.stdout)
logger = logging.getLogger("amazon")


# 1. Setup ---------------------------------------------------------------------
@dataclass(frozen=True)
class Config:
    data_file: str = "data/amazon.csv"
    output_dir: str = "output"
    # Reviewer columns are left out on purpose, so they are never loaded.
    columns: tuple = ("product_id", "product_name", "category", "discounted_price",
                      "actual_price", "discount_percentage", "rating", "rating_count")
    numeric_columns: tuple = ("discounted_price", "actual_price", "discount_percentage",
                              "rating", "rating_count")
    # Manual correction carried over from the 2023 article (source value was "|").
    rating_fixes: tuple = (("B08L12N5H1", 4.0),)
    dedup_rule: str = "max_rating_count"
    band_edges: tuple = (-1, 0, 20, 40, 60, 80, 100)
    band_labels: tuple = ("0%", "1-20%", "21-40%", "41-60%", "61-80%", "81-100%")
    n_boot: int = 2000
    seed: int = 42
    min_category_n: int = 30
    # Trendline label printed on the 2023 chart, used to test how it was computed.
    old_slope: float = -0.270544
    old_r2: float = 0.0259947


CFG = Config()
logger.info("Config ready")


def find_root(marker: str) -> Path:
    """Walk up from this file, so the script runs from any working folder."""
    here = Path(__file__).resolve().parent
    for folder in [here, *here.parents]:
        if (folder / marker).exists():
            return folder
    raise FileNotFoundError(f"{marker} not found. Download it from Kaggle into data/.")


logger.info("find_root defined")


# 2-3. Load and clean ----------------------------------------------------------
def to_number(values: pd.Series) -> pd.Series:
    return pd.to_numeric(values.str.replace(r"[₹,%]", "", regex=True), errors="coerce")


def load_and_clean(path: Path) -> pd.DataFrame:
    out = pd.read_csv(path, usecols=list(CFG.columns), dtype=str)
    for col in CFG.numeric_columns:
        parsed = to_number(out[col])
        for idx in out.index[parsed.isna() & out[col].notna()]:
            logger.info("Unparseable %s: %r (product_id %s)", col, out.at[idx, col], out.at[idx, "product_id"])
        out[col] = parsed
    for product_id, value in CFG.rating_fixes:
        out.loc[out["product_id"] == product_id, "rating"] = value
        logger.info("Manual rating fix: %s -> %.1f", product_id, value)
    out["main_category"] = out["category"].str.split("|").str[0]
    return out


logger.info("to_number and load_and_clean defined")


# 4-5. Quality checks and duplicates -------------------------------------------
def quality_checks(listings: pd.DataFrame) -> pd.Series:
    computed = (1 - listings["discounted_price"] / listings["actual_price"]) * 100
    return pd.Series({
        "rows": len(listings),
        "unique product_id": listings["product_id"].nunique(),
        "extra rows from repeated ids": listings["product_id"].duplicated().sum(),
        "fully identical rows (loaded columns)": listings.duplicated().sum(),
        "missing rating": listings["rating"].isna().sum(),
        "missing rating_count": listings["rating_count"].isna().sum(),
        "discount stated vs computed differs > 1 point":
            ((computed - listings["discount_percentage"]).abs() > 1).sum(),
        "discounted price above actual price":
            (listings["discounted_price"] > listings["actual_price"]).sum(),
        "rows with 0% discount": (listings["discount_percentage"] == 0).sum(),
    })


def deduplicate(frame: pd.DataFrame, rule: str) -> pd.DataFrame:
    """Keep one row per product_id. Ties keep the row that comes first in the file."""
    if rule == "first":
        return frame.drop_duplicates("product_id", keep="first")
    if rule == "last":
        return frame.drop_duplicates("product_id", keep="last")
    sort_col, ascending = {"max_rating_count": ("rating_count", False),
                           "lowest_price": ("discounted_price", True)}[rule]
    ordered = frame.sort_values(sort_col, ascending=ascending, kind="stable", na_position="last")
    return ordered.drop_duplicates("product_id").sort_index()


logger.info("quality_checks and deduplicate defined")


# 6. Association ---------------------------------------------------------------
def association(frame: pd.DataFrame) -> dict:
    x, y = frame["discount_percentage"], frame["rating"]
    slope, _ = np.polyfit(x, y, 1)
    r = x.corr(y)
    return {"n": len(frame), "pearson r": r, "spearman rho": x.rank().corr(y.rank()),
            "slope per 10 points": slope * 10, "R2": r ** 2}


def bootstrap_interval(frame: pd.DataFrame) -> tuple:
    """95% interval for r. Treats products as independent, which is only approximately true."""
    rng = np.random.default_rng(CFG.seed)
    x = frame["discount_percentage"].to_numpy()
    y = frame["rating"].to_numpy()
    out = np.empty(CFG.n_boot)
    for i in range(CFG.n_boot):
        idx = rng.integers(0, len(x), len(x))
        out[i] = np.corrcoef(x[idx], y[idx])[0, 1]
    low, high = np.percentile(out, [2.5, 97.5])
    return float(low), float(high)


logger.info("association and bootstrap_interval defined")


# 7, 9. Charts -----------------------------------------------------------------
def box_chart(groups: list, labels: list, xlabel: str, ylabel: str, title: str,
              ylim: tuple, path: Path) -> None:
    fig, ax = plt.subplots(figsize=(9, 5))
    ax.boxplot(groups, showmeans=True)
    ax.set_xticks(range(1, len(groups) + 1), [f"{name}\nn={len(g)}" for name, g in zip(labels, groups)])
    ax.set_ylim(*ylim)
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)
    logger.info("Saved %s", path.name)


logger.info("box_chart defined")


def show(title: str, table) -> None:
    print(f"\n=== {title} ===")
    print(table.to_string())


def main() -> None:
    root = find_root(CFG.data_file)
    out_dir = root / CFG.output_dir
    out_dir.mkdir(exist_ok=True)

    listings = load_and_clean(root / CFG.data_file)
    checks = quality_checks(listings)
    show("Data quality", checks)

    products = deduplicate(listings, CFG.dedup_rule)
    assert products["product_id"].is_unique
    assert len(products) == listings["product_id"].nunique()
    logger.info("products: %d rows, one per product_id (rule: %s)", len(products), CFG.dedup_rule)

    # Question 1
    q1 = pd.DataFrame({
        "all products": association(products),
        "without 0% discount": association(products[products["discount_percentage"] > 0]),
        # Proxy for product variants that share one rating pool.
        "one per shared rating pool":
            association(products.drop_duplicates(["main_category", "rating", "rating_count"])),
    }).T
    show("Discount vs rating", q1.round(4))
    ci_low, ci_high = bootstrap_interval(products)
    logger.info("95%% interval for r: %.3f to %.3f", ci_low, ci_high)

    band = pd.cut(products["discount_percentage"], bins=list(CFG.band_edges), labels=list(CFG.band_labels))
    ratings = products.groupby(band, observed=False)["rating"]
    by_band = ratings.agg(["count", "mean", "median"])
    by_band["share rated below 4.0 (%)"] = ratings.apply(lambda s: (s < 4).mean() * 100)
    show("Rating by discount band", by_band.round(2))
    box_chart([products.loc[band == label, "rating"] for label in CFG.band_labels], list(CFG.band_labels),
              "Discount band (orange line = median, green triangle = mean)", "Product rating (1-5)",
              "Ratings overlap heavily across discount bands", (1, 5.1),
              out_dir / "rating_by_discount_band.png")

    # Question 3
    old = listings.dropna(subset=["rating_count"])
    old = old[old["discount_percentage"] > 0]
    units = {
        "one row per listing entry": old,
        "one row per product": deduplicate(old, CFG.dedup_rule),
        "one point per (discount, rating) pair": old.drop_duplicates(["discount_percentage", "rating"]),
    }
    q3 = pd.DataFrame({name: association(frame) for name, frame in units.items()}).T
    q3["slope per 100 points"] = q3["slope per 10 points"] * 10
    show("Why the 2023 trendline differs", q3[["n", "slope per 100 points", "R2"]].round(6))
    points = q3.loc["one point per (discount, rating) pair"]
    assert abs(points["slope per 100 points"] - CFG.old_slope) < 1e-5
    assert abs(points["R2"] - CFG.old_r2) < 1e-6
    logger.info("Old trendline reproduced only when fitted on chart points, not on products")

    # Question 2
    by_category = products.groupby("main_category").agg(
        products=("product_id", "size"),
        mean_discount=("discount_percentage", "mean"),
        median_discount=("discount_percentage", "median"),
        q25=("discount_percentage", lambda s: s.quantile(0.25)),
        q75=("discount_percentage", lambda s: s.quantile(0.75)),
        mean_rating=("rating", "mean"),
    ).sort_values("products", ascending=False, kind='stable')
    by_category["comparable"] = by_category["products"] >= CFG.min_category_n
    large = list(by_category.index[by_category["comparable"]])
    show("Discount by category", by_category.round(2))
    box_chart([products.loc[products["main_category"] == n, "discount_percentage"] for n in large], large,
              "Main category (orange line = median, green triangle = mean)", "Discount (%)",
              "Listed discounts in the four large categories", (-3, 100),
              out_dir / "discount_by_category.png")

    # Is the link a category effect?
    rows = {}
    for name in large:
        part = products[products["main_category"] == name]
        low, high = bootstrap_interval(part)
        rows[name] = {"n": len(part), "r": part["discount_percentage"].corr(part["rating"]),
                      "95% low": low, "95% high": high}
    within = pd.DataFrame(rows).T
    show("Correlation inside each large category", within.round(3))
    subset = products[products["main_category"].isin(large)]
    cols = ["discount_percentage", "rating"]
    centred = subset[cols] - subset.groupby("main_category")[cols].transform("mean")
    r_pooled = subset["discount_percentage"].corr(subset["rating"])
    r_within = centred["discount_percentage"].corr(centred["rating"])
    logger.info("Large categories: r ignoring category = %.3f | r after removing category averages = %.3f",
                r_pooled, r_within)

    metrics = {
        "quality": {k: int(v) for k, v in checks.items()},
        "products": len(products),
        "discount_vs_rating": q1.to_dict(orient="index"),
        "r_interval_95": [ci_low, ci_high],
        "by_discount_band": by_band.to_dict(orient="index"),
        "trendline_units": q3[["n", "slope per 100 points", "R2"]].to_dict(orient="index"),
        "by_category": by_category.to_dict(orient="index"),
        "within_category": within.to_dict(orient="index"),
        "r_large_pooled": r_pooled,
        "r_large_within": r_within,
    }
    (out_dir / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    logger.info("Saved metrics.json")


if __name__ == "__main__":
    main()
