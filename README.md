# Amazon India Product Listings: Do Bigger Discounts Go With Lower Ratings?

A small descriptive analysis of a snapshot of Amazon India product listings, using Python and pandas.

[Read the article on Medium](https://medium.com/@wiradp/amazon-sales-data-analyst-46c87221a605)

**This is not sales data.** The dataset has no orders, quantities sold, revenue or dates.

## Short answers

1. **Discount and rating:** the link is negative and weak (r = -0.161, 95% bootstrap interval -0.210 to -0.114). Ten extra discount points go with a rating about 0.022 lower. This is an association, not a cause.
2. **Categories:** only 4 of 9 categories have at least 30 products. Median listed discounts range from 5% to 56%.
3. **Counting method:** the trendline in the 2023 version of this project was fitted on chart points instead of products, so its numbers were wrong.

## Question 1: discount vs rating

| Analysis | n | r | R² |
|---|---|---|---|
| All products | 1,351 | -0.161 | 0.026 |
| Without 0% discount | 1,304 | -0.137 | 0.019 |
| One product per shared rating pool (proxy for variants) | 1,197 | -0.169 | 0.029 |

![Rating by discount band](output/rating_by_discount_band.png)

The link does not disappear inside categories. Across the four large categories, r is -0.162 when category is ignored and -0.182 after removing category averages.

| Category | Products | r | 95% interval |
|---|---|---|---|
| Electronics | 490 | -0.193 | -0.268 to -0.117 |
| Home&Kitchen | 448 | -0.238 | -0.320 to -0.144 |
| Computers&Accessories | 375 | -0.103 | -0.220 to 0.012 |
| OfficeProducts | 31 | -0.135 | -0.430 to 0.238 |

For the last two, the interval includes zero, so there is no clear link there.

## Question 2: discounts by category

| Category | Products | Median discount | Middle half |
|---|---|---|---|
| Computers&Accessories | 375 | 56% | 40% to 66% |
| Electronics | 490 | 52% | 31% to 67% |
| Home&Kitchen | 448 | 41.5% | 28% to 53% |
| OfficeProducts | 31 | 5% | 0% to 17.5% |

![Discount by category](output/discount_by_category.png)

The other five categories have one or two products each and are not compared.

## Question 3: why the old trendline differs

Same filters as the old chart (discount above 0%, rating count present), three different units:

| Unit fitted | n | Rating change per 100 discount points | R² |
|---|---|---|---|
| One row per listing entry | 1,414 | -0.189 | 0.017 |
| One row per product | 1,302 | -0.202 | 0.019 |
| One point per (discount, rating) pair | 614 | -0.271 | 0.026 |

Only the last row matches the old label (-0.271, R² 0.026). The likely cause is that the chart merged products with the same discount and rating into one mark.

In the chart below, bubble size shows how many products share one position (up to 14).

![Lines fitted on dots and on products](output/dots_vs_products.png)

## Method choices

- **One row per product.** 1,465 rows hold 1,351 products. For repeated IDs, the row with the highest rating count is kept. Three other rules give almost the same result.
- **0% discount is kept**, because it is a real value.
- **One manual correction:** a rating stored as `|` (product `B08L12N5H1`) is set to 4.0, as recorded in 2023.
- **No p-values.** Product variants can share ratings, so products are not fully independent.
- **Reviewer columns are never loaded.**

## Limitations

- One snapshot with no dates. It may not represent the full Amazon catalog.
- The rating is a product average, not a rating per buyer.
- Brand, price level, product quality and listing age are not tested.
- Review text is not analysed.

## Run it

Tested with Python 3.10.12.

1. Download the [Amazon Sales Dataset](https://www.kaggle.com/datasets/karkavelrajaj/amazon-sales-dataset) from Kaggle and place `amazon.csv` in `data/`.
2. Install and run:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python amazon_analysis.py
```

`amazon_analysis.ipynb` shows the same steps and explains each calculation, chart and table. Results are written to `output/`: `metrics.json` and all figures, including the table images used in the article.

SHA-256 of the data file used: `4ba126c4ba8edd35e62e94ce1c853073d832de380184ab4f5f97d1e314882c77`

## Changelog

**December 2026**
- Rewrote the analysis from Excel and Tableau into a reproducible Python notebook and script.
- Corrected the trendline, which had been fitted on chart points.
- Removed category rankings based on one or two products.
- Removed sales, revenue and cause-and-effect claims that the data cannot support.
- Removed the dataset file from the repository and the link to the 2023 dashboard.

## License and data

- **Code:** MIT, see [LICENSE.md](LICENSE.md).
- **Data:** not included. [Amazon Sales Dataset](https://www.kaggle.com/datasets/karkavelrajaj/amazon-sales-dataset) by karkavelrajaj, [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). The charts and metrics here are derived from it, for non-commercial use.

## Author

[Wira Dhana Putra](https://wiradp.github.io/)
