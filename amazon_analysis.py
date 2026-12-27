"""Amazon India product listings: discount vs rating (descriptive analysis).

Script version of amazon_analysis.ipynb. Run:  python amazon_analysis.py
Input : data/amazon.csv (download from Kaggle, CC BY-NC-SA 4.0; not included in the repo)
Output: tables in the terminal, six images and metrics.json in output/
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
    """All settings in one read-only place.

    frozen=True means a value cannot be changed by accident in a later cell, so every
    section of the script uses the same settings.
    """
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
    """Find the project root folder, so the script runs from any working folder.

    Args:
        marker: a file path that exists only below the project root, here "data/amazon.csv".

    Returns:
        The first folder, starting at the folder of this script and moving upwards, that contains marker.

    Raises:
        FileNotFoundError: if no folder up to the top of the disk contains marker.
    """
    here = Path(__file__).resolve().parent
    for folder in [here, *here.parents]:
        if (folder / marker).exists():
            return folder
    raise FileNotFoundError(f"{marker} not found. Download it from Kaggle into data/.")


logger.info("find_root defined")


# 2-3. Load and clean ----------------------------------------------------------
def to_number(values: pd.Series) -> pd.Series:
    """Turn text such as "₹1,099", "64%" or "4.2" into numbers.

    Args:
        values: a column read as text.

    Returns:
        A numeric column. The rupee sign, commas and % are removed first. Text that still is not
        a number becomes NaN (missing) instead of stopping the run; load_and_clean() reports those cases.
    """
    return pd.to_numeric(values.str.replace(r"[₹,%]", "", regex=True), errors="coerce")


def load_and_clean(path: Path) -> pd.DataFrame:
    """Read the CSV as text and turn it into a typed table that is ready for analysis.

    Steps:
        1. Convert every column in CFG.numeric_columns with to_number().
        2. Log each value that was present but could not be converted, so nothing disappears silently.
        3. Apply the manual corrections listed in CFG.rating_fixes.
        4. Add main_category, the part of category before the first "|".

    Args:
        path: location of amazon.csv.

    Returns:
        A typed table with the added column main_category.
    """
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
    """Count the problems that would change a total or an average.

    Args:
        listings: the cleaned table, one row per listing entry.

    Returns:
        A Series of counts: rows, unique and repeated IDs, identical rows, missing values,
        disagreement between stated and computed discount, impossible prices and 0% discounts.
    """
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
    """Keep one row per product_id.

    Args:
        frame: a table that may contain the same product_id more than once.
        rule: how to choose the copy to keep.
            "first"            : the first copy in the file.
            "last"             : the last copy in the file.
            "max_rating_count" : the copy with the most ratings (missing counts come last).
            "lowest_price"     : the copy with the lowest discounted_price.

    Returns:
        A table with one row per product_id. For the two sorting rules, ties keep the row that
        comes first in the file (stable sort), and the original row order is restored.

    Raises:
        KeyError: if rule is not one of the four names.
    """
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
    """Measure how rating moves together with discount.

    Args:
        frame: a table with the columns discount_percentage and rating, without missing values.

    Returns:
        A dict with:
            n                   : number of rows used.
            pearson r           : strength and direction of a straight-line link, from -1 to 1.
            spearman rho        : the same calculation on ranks, less sensitive to extreme values.
            slope per 10 points : change in rating along the fitted line for 10 extra discount points.
            R2                  : r squared, the share of rating variation that the line accounts for.

    Note:
        It describes an association. It cannot show that discount causes a rating.
    """
    x, y = frame["discount_percentage"], frame["rating"]
    slope, _ = np.polyfit(x, y, 1)
    r = x.corr(y)
    return {"n": len(frame), "pearson r": r, "spearman rho": x.rank().corr(y.rank()),
            "slope per 10 points": slope * 10, "R2": r ** 2}


def bootstrap_interval(frame: pd.DataFrame) -> tuple:
    """95% interval for Pearson r, from a bootstrap.

    Each of CFG.n_boot rounds draws as many products as the table has, with replacement, and
    recalculates r. CFG.seed makes the result repeatable.

    Args:
        frame: a table with the columns discount_percentage and rating.

    Returns:
        (low, high): the 2.5th and 97.5th percentiles of r across the rounds.

    Note:
        Rows are treated as independent. Product variants can share ratings, so the true
        uncertainty is probably somewhat wider.
    """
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
    """Draw and save a box plot, one box per group.

    Why a box plot: it shows the spread, not only one average per group. The line is the median,
    the triangle the mean, the box the middle half, and circles are unusual values.

    Args:
        groups: one series of values per box.
        labels: name of each box; the number of values is added under it.
        xlabel, ylabel, title: chart texts.
        ylim: (lowest, highest) value of the y-axis.
        path: PNG file to write.
    """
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


def table_image(header: list, rows: list, widths: list, path: Path) -> None:
    """Draw a small table as a PNG, for platforms that cannot show real tables.

    Args:
        header: column titles.
        rows: list of rows; every value is already formatted as text.
        widths: width of each column as a fraction of the table (they add up to 1).
        path: PNG file to write.

    Returns:
        Nothing. The image is saved to disk.

    Note:
        It only changes the look: dark header row, grey borders, left-aligned first column.
    """
    fig, ax = plt.subplots(figsize=(10, 0.55 * (len(rows) + 1) + 0.3))
    ax.axis("off")
    table = ax.table(cellText=rows, colLabels=header, colWidths=widths, cellLoc="center", bbox=[0, 0, 1, 1])
    table.auto_set_font_size(False)
    table.set_fontsize(12)
    for (row, col), cell in table.get_celld().items():
        cell.set_edgecolor("#cccccc")
        if row == 0:
            cell.set_facecolor("#1f3a5f")
            cell.set_text_props(color="white", weight="bold")
        if col == 0:
            cell.set_text_props(ha="left")
    fig.savefig(path, dpi=160, bbox_inches="tight", pad_inches=0.1)
    plt.close(fig)
    logger.info("Saved %s", path.name)


logger.info("table_image defined")


def bubble_chart(dots: pd.DataFrame, products: pd.DataFrame, path: Path) -> None:
    """Draw why a line fitted on chart dots differs from a line fitted on products.

    Products with the same discount and rating sit on one position. Bubble area shows how many.

    Args:
        dots: one row per (discount, rating) pair.
        products: one row per product.
        path: PNG file to write.
    """
    per_dot = products.groupby(["discount_percentage", "rating"]).size().reset_index(name="products")
    logger.info("Most products behind one dot: %d", per_dot["products"].max())
    fig, ax = plt.subplots(figsize=(10, 5.5))
    ax.scatter(per_dot["discount_percentage"], per_dot["rating"], s=per_dot["products"] * 14,
               alpha=0.35, color="#4c78a8", edgecolors="none")
    ends = np.array([per_dot["discount_percentage"].min(), per_dot["discount_percentage"].max()])
    for frame, color, style, label in [(dots, "#d62728", "--", "Fitted on dots"),
                                       (products, "#111111", "-", "Fitted on products")]:
        slope, intercept = np.polyfit(frame["discount_percentage"], frame["rating"], 1)
        ax.plot(ends, intercept + slope * ends, style, color=color, linewidth=2.2,
                label=f"{label}: {slope * 100:.3f} per 100 discount points")
    ax.set_xlabel("Discount (%), products with a discount above 0%")
    ax.set_ylabel("Product rating (1-5)")
    ax.set_title("A bigger bubble means more products share the same spot")
    ax.legend(loc="lower left")
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)
    logger.info("Saved %s", path.name)


logger.info("bubble_chart defined")


def show(title: str, table) -> None:
    """Print a table with a heading in the terminal.

    Args:
        title: heading text.
        table: a pandas Series or DataFrame.
    """
    print(f"\n=== {title} ===")
    print(table.to_string())


def main() -> None:
    """Run all sections in order: load, check, answer the three questions, save images and metrics."""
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

    # Images: why dots differ from products, then the three summary tables
    bubble_chart(units["one point per (discount, rating) pair"], units["one row per product"],
                 out_dir / "dots_vs_products.png")
    check_names = {"all products": "All products", "without 0% discount": "Without 0% discount",
                   "one per shared rating pool": "One per shared rating group"}
    table_image(["How it was counted", "Products", "Correlation (r)", "R²"],
                [[check_names[name], f"{int(v['n']):,}", f"{v['pearson r']:.3f}", f"{v['R2']:.3f}"]
                 for name, v in q1.iterrows()],
                [0.45, 0.17, 0.21, 0.17], out_dir / "three_checks.png")
    table_image(["Category", "Products", "Correlation (r)", "95% range"],
                [[name.replace("&", " & ").replace("OfficeProducts", "Office Products"), f"{int(v['n'])}",
                  f"{v['r']:.3f}", f"{v['95% low']:.3f} to {v['95% high']:.3f}"]
                 for name, v in within.iterrows()],
                [0.37, 0.15, 0.2, 0.28], out_dir / "within_category.png")
    unit_names = {"one row per listing entry": "Every listing row", "one row per product": "Every product",
                  "one point per (discount, rating) pair": "Every dot on the chart"}
    table_image(["The line is fitted on", "n", "Change per 100 points", "R²"],
                [[unit_names[name], f"{int(v['n']):,}", f"{v['slope per 100 points']:.3f}", f"{v['R2']:.3f}"]
                 for name, v in q3.iterrows()],
                [0.3, 0.12, 0.45, 0.13], out_dir / "three_units.png")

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
