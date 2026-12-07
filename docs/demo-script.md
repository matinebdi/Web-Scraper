# Demo script

Six short demos of Web Scraper, each one a single idea you can record on its own. Together they take about eight minutes. Every address and selector below was run through the application on 2026-12-07 and gave the result written next to it.

The demos use two practice sites that exist to be scraped, [toscrape.com](https://toscrape.com/) and [scrapethissite.com](https://www.scrapethissite.com/). Keep the page counts as written: the point of the application is to be polite.

## Before you record

- Start the application from the Start menu (**Web Scraper**) or with `uv run python main.py`.
- Google Chrome must be installed for demo 4.
- Check your internet connection by opening `https://books.toscrape.com/` in a browser.
- For a clean first frame, start with an empty history and no recipes: close the application and move the `scrapelab` folder in your home folder somewhere else. Skip this if you want to keep what is in it.
- Record at the window's starting size. Pick the theme first with the **☼** button; the dark theme reads well on video.
- Each run pauses between pages (2 seconds unless you change **Delay, seconds**). Leave the pause in the recording once, in demo 2, and say why it is there. Cut it in the others if you need the time.

## The order

| # | Demo | Shows | Time |
| --- | --- | --- | --- |
| 1 | One page, no settings | Auto-detect and the robots.txt check | 1 min |
| 2 | A product list over three pages | Your own selectors, following pages, export | 2 min |
| 3 | A table | Table detection, Excel export | 1 min |
| 4 | A page built by JavaScript | Chrome mode and the live preview | 2 min |
| 5 | A page the site does not want scraped | The refusal, with the rule | 1 min |
| 6 | Stop, recipes and history | Staying in control | 1 min |

If you only record one, record demo 4. If you record two, add demo 5.

---

## Demo 1: one page, no settings

**The idea:** paste an address and get data, without writing anything.

1. In **Page address**, paste `https://books.toscrape.com/`
2. Press **Analyse**.

**What appears**

- Next to the address: **✓ robots.txt allows this page**.
- Four tabs after **Live preview**: Links (94 rows), Images (20), Headings (21), Metadata (6).
- The activity log shows the robots.txt check first, then the page.

**Say:** "I pasted an address and pressed one button. Before it downloaded anything, the application read the site's robots.txt, the file where a site says what scrapers may visit. Then it found every link, image and heading on the page by itself."

Click through the tabs slowly. End on **Links**.

---

## Demo 2: a product list over three pages

**The idea:** say what one item looks like, and the application builds a table from every item on every page.

1. **Page address:** `https://books.toscrape.com/`
2. Under **WHAT TO EXTRACT**, choose **My selectors**.
3. **Each item on the page:** `article.product_pod`
4. Under **Fields**, press **Add field** three times and fill in:

   | Name | CSS selector | Attribute |
   | --- | --- | --- |
   | `title` | `h3 a` | `title` |
   | `price` | `p.price_color` | |
   | `rating` | `p.star-rating` | `class` |

5. Under **CRAWL**, **Next-page link:** `li.next a`
6. **Max pages:** `3`
7. Press **Run**.

**What appears**

- The status bar counts the pages and rows as they arrive.
- A **Records** tab with 60 rows: the address of the page each row came from, then title, price and rating. The first row is *A Light in the Attic*, £51.77, `star-rating Three`.
- The run ends as **Finished at the page limit**: the site has more pages, and the application stopped at the three you allowed.

**Say, during the pause between pages:** "It waits between pages on purpose. A scraper that asks for pages as fast as it can is a burden on the site. The shortest pause the application allows is one second, and it never visits more than 50 pages in one run."

8. Press **CSV** next to **Export** and save the file. Open it to show the 60 rows.

---

## Demo 3: a table

**The idea:** tables on a page become tables you can open in Excel.

1. **Page address:** `https://www.scrapethissite.com/pages/forms/`
2. Choose **Auto-detect** and leave only **Tables** ticked.
3. **Max pages:** `1`
4. Press **Run**.

**What appears**

- A **Table 1** tab with 25 rows of hockey teams: Team Name, Year, Wins, Losses, OT Losses, Win %, Goals For, Goals Against, + / -. The first row is the Boston Bruins in 1990.

5. Press **Excel** and save. Open the file.

**Say:** "The column names come from the table's own header row. The same result can be saved as CSV, JSON, Excel or a SQLite database."

---

## Demo 4: a page built by JavaScript

**The idea:** some pages are empty until a browser runs their code. The application can use a hidden Chrome for those, and shows you what that Chrome sees.

**Part one: without Chrome**

1. **Page address:** `https://quotes.toscrape.com/js/`
2. Choose **My selectors**.
3. **Each item on the page:** `div.quote`
4. Fields:

   | Name | CSS selector | Attribute |
   | --- | --- | --- |
   | `quote` | `span.text` | |
   | `author` | `small.author` | |

5. **Max pages:** `1`. Leave **Load pages with Chrome** unticked.
6. Press **Run**.

**What appears:** the run finishes with 0 rows. Open **Live preview**, then **HTML**: the page that arrived holds a script and no quotes.

**Say:** "Nothing. The quotes are not in the page the server sends. They are put there by JavaScript, and a plain download does not run JavaScript."

**Part two: with Chrome**

7. Tick **Load pages with Chrome**.
8. **Next-page link:** `li.next a`, **Max pages:** `2`
9. Click the **Live preview** tab so it is in view, then press **Run**.

**What appears**

- The **● Live** badge comes on and pictures of the hidden browser arrive about three times a second: the page loading, then scrolling down, then each matched quote outlined.
- **Pages so far** fills with one small picture for each page.
- A **Records** tab with 20 rows. The first quote is by Albert Einstein.

**Say:** "Same settings, one tick. The application starts Chrome without a window, and this is what that Chrome sees, live. The outlines are the elements my selector matched, so I can check that I picked the right thing."

This is the demo to slow down for. Let the scrolling and the outlines play in full.

---

## Demo 5: a page the site does not want scraped

**The idea:** when a site says no, the application stops and shows you the rule.

1. **Page address:** `https://www.scrapethissite.com/lessons/`
2. Press **Run**.

**What appears**

- Next to the address: **✕ robots.txt blocks this page**.
- A **Refused by robots.txt** card with the chip **✕ Not downloaded**, the address you entered, and the rule that matched:

  ```text
  User-agent: *
  Disallow: /lessons/
  ```

- The status bar says **Refused by robots.txt** and **Nothing downloaded**.

**Say:** "The site's robots.txt asks scrapers to stay out of this folder, so the application did not download the page. There is no setting to switch this off. It shows the exact rule, so I know why, and I can pick another page."

Press **View robots.txt** to open the file in your browser if you want to show where the rule comes from.

---

## Demo 6: stop, recipes and history

**The idea:** you can stop at any moment, and you do not have to type settings twice.

**Stop**

1. Set up demo 2 again, with **Max pages:** `10`.
2. Press **Run**. When the status bar shows the second page, press **Stop**.

**What appears:** the status becomes **Stopped**, and the rows collected so far stay in the table, ready to export.

**Recipes**

3. Press **Save recipe** and name it `books`.
4. Change the address and the selectors to anything else.
5. Press **Open recipe**, choose `books`, and every setting comes back.

**History**

6. Press **History**: every run is listed, newest first, with its address, how it ended, and its pages, rows and duration.

**Theme**

7. Press **☼** to switch between the light and the dark theme.

**Say:** "A recipe is the whole set of settings under a name. History keeps what I ran and how it ended, including the run I stopped and the one that was refused."

---

## The same thing without the window

For a terminal demo, from the project folder:

```sh
uv run python main.py --headless https://books.toscrape.com/
uv run python main.py --headless https://books.toscrape.com/ --max-pages 3 --next "li.next a"
uv run python main.py --headless https://www.scrapethissite.com/lessons/
```

The first prints four datasets with 141 rows. The second follows three pages. The third is refused and prints the rule.

## If something goes differently

| What you see | Why | What to do |
| --- | --- | --- |
| "robots.txt could not be read" | The site did not answer, or you are offline. The application asks nothing of a site whose rules it cannot read. | Check the connection and run again. |
| Chrome mode fails on the first run | The first run downloads the Chrome driver and needs the internet. | Run it once before recording. |
| Fewer rows than written here | The practice sites change now and then. | The demo still works; say the number you see. |
| A run takes long | The pause between pages. | Lower **Delay, seconds** to `1`, the shortest allowed. |
| An address is refused as "another site" | A run stays on the site of the address you typed. | Start from a page on the site you want. |
