# Demo script

Nine short demos of Web Scraper, each one a single idea you can record on its own. Together they take about eleven minutes. The addresses and selectors of demos 1 to 8 were run through the application's engine on 2026-12-07 and 2026-12-08 and gave the results written next to them. In demo 9 the selectors are made by your click, so say the ones you see.

The demos use two practice sites that exist to be scraped, [toscrape.com](https://toscrape.com/) and [scrapethissite.com](https://www.scrapethissite.com/). Keep the page counts as written: the point of the application is to be polite.

## Before you record

- Start the application from the Start menu (**Web Scraper**) or with `uv run python main.py`.
- Google Chrome must be installed: the application loads pages with Chrome unless you choose otherwise.
- Run one page once before recording. The very first Chrome run downloads the Chrome driver and takes longer.
- Check your internet connection by opening `https://books.toscrape.com/` in a browser.
- For a clean first frame, start with an empty history and no recipes: close the application and move the work folder (`scrapelab` in your home folder) somewhere else, or start with another one: `uv run python main.py --work-dir ~/scrapelab-demo`. Skip this if you want to keep what is in it. The **Work folder** button in the header opens the folder in use.
- Record at the window's starting size. Pick the theme first with the **☼** button; the dark theme reads well on video.
- Each run pauses between pages (2 seconds unless you change **Delay, seconds**). Leave the pause in the recording once, in demo 2, and say why it is there. Cut it in the others if you need the time.

## The setting to know

Under **HOW TO LOAD PAGES** on the left there is one choice of three:

| Choice | What happens |
| --- | --- |
| **Chrome, shown here** (the starting choice) | A hidden Chrome loads the page, and the **Live preview** tab shows it loading, scrolling and the matched items outlined. |
| **Chrome, in its own window** | A real Chrome window opens on the screen and you watch it work. The Live preview shows the pictures as well. |
| **Fast, no browser** | A plain download. Quicker, but it misses content that JavaScript builds. |

Below it, **Show the pictures** (ticked at the start) fetches the images a run finds and shows them in the Images table.

## The order

| # | Demo | Shows | Time |
| --- | --- | --- | --- |
| 1 | One page, no settings | Chrome at work, auto-detect, the pictures | 2 min |
| 2 | A product list over three pages | Your own selectors, following pages, export | 2 min |
| 3 | A table | Table detection, Excel export | 1 min |
| 4 | A page built by JavaScript | Why Chrome matters | 2 min |
| 5 | Chrome in its own window | The real browser, on screen | 1 min |
| 6 | A page the site does not want scraped | The refusal, with the rule | 1 min |
| 7 | Saving the files | The files themselves, and where they go | 1 min |
| 8 | Stop, recipes and history | Staying in control | 1 min |
| 9 | Pick on the page | Selectors from one click | 1 min |

If you only record one, record demo 1. If you record two, add demo 6.

---

## Demo 1: one page, no settings

**The idea:** paste an address, press one button, and watch the application do the rest.

1. In **Page address**, paste `https://books.toscrape.com/`
2. Press **Analyse**.

**What appears, in this order**

- Next to the address: **✓ robots.txt allows this page**.
- The **Live preview** tab comes into view by itself: pictures of Chrome loading the page, then scrolling down it.
- When the page is read, the first table comes into view. There are four tabs after **Live preview**: Links (94 rows), Images (20), Headings (21), Metadata (6).
- The status bar says **Saving files** and counts **File 1 of 20**, **File 2 of 20**…: the application is fetching the book covers.
- The **Images** tab comes into view with the covers themselves in the first column, one per row.

**Say:** "I pasted an address and pressed one button. Before it downloaded anything, the application read the site's robots.txt, the file where a site says what scrapers may visit. Then it opened the page in Chrome, which you saw here, found every link, image and heading by itself, and fetched the pictures."

Click through the tabs slowly. End on **Images**.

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

- In the **Live preview**, each page loads, scrolls, and then every book is outlined: those are the items your selector matched.
- The status bar counts the pages and rows as they arrive.
- A **Records** tab with 60 rows: the address of the page each row came from, then title, price and rating. The first row is *A Light in the Attic*, £51.77, `star-rating Three`.
- The run ends as **Finished at the page limit**: the site has more pages, and the application stopped at the three you allowed.

**Say, during the pause between pages:** "It waits between pages on purpose. A scraper that asks for pages as fast as it can is a burden on the site. The shortest pause the application allows is one second, and it never visits more than 50 pages in one run."

8. Press **CSV** next to **Export** and save the file; the save dialog starts in the `exports` folder of the work folder. Open it to show the 60 rows.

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

**The idea:** some pages are empty until a browser runs their code. That is why the application uses Chrome.

**Part one: without a browser**

1. **Page address:** `https://quotes.toscrape.com/js/`
2. Choose **My selectors**.
3. **Each item on the page:** `div.quote`
4. Fields:

   | Name | CSS selector | Attribute |
   | --- | --- | --- |
   | `quote` | `span.text` | |
   | `author` | `small.author` | |

5. **Max pages:** `1`. Under **HOW TO LOAD PAGES**, choose **Fast, no browser**.
6. Press **Run**.

**What appears:** the run finishes with 0 rows. Open **Live preview**, then **HTML**: the page that arrived holds a script and no quotes.

**Say:** "Nothing. The quotes are not in the page the server sends. They are put there by JavaScript, and a plain download does not run JavaScript."

**Part two: with Chrome**

7. Under **HOW TO LOAD PAGES**, choose **Chrome, shown here**.
8. **Next-page link:** `li.next a`, **Max pages:** `2`
9. Press **Run**.

**What appears**

- The **Live preview** comes into view, the **● Live** badge comes on and pictures of the browser arrive about three times a second: the page loading, then scrolling down, then each matched quote outlined.
- **Pages so far** fills with one small picture for each page.
- A **Records** tab with 20 rows. The first quote is by Albert Einstein.

**Say:** "Same settings, one choice changed. This is what Chrome sees, live. The outlines are the elements my selector matched, so I can check that I picked the right thing."

Let the scrolling and the outlines play in full.

---

## Demo 5: Chrome in its own window

**The idea:** the browser is real, and you can watch it directly.

1. Keep the settings of demo 4.
2. Under **HOW TO LOAD PAGES**, choose **Chrome, in its own window**.
3. Press **Run**.

**What appears:** a Chrome window opens on the screen, loads the page, scrolls down it, outlines the quotes, goes to the next page, and closes when the run ends. The application shows the same pictures in the **Live preview** and ends with the same 20 rows.

**Say:** "Nothing is hidden. This is an ordinary Chrome, driven by the application. It tells the site honestly what it is, and it follows the same rules as before."

Leave the Chrome window alone while it works: the run reads the page that window shows.

---

## Demo 6: a page the site does not want scraped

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

- The status bar says **Refused by robots.txt** and **Nothing downloaded**. Chrome was never started.

**Say:** "The site's robots.txt asks scrapers to stay out of this folder, so the application did not download the page. There is no setting to switch this off. It shows the exact rule, so I know why, and I can pick another page."

Press **View robots.txt** to open the file in your browser if you want to show where the rule comes from.

---

## Demo 7: saving the files

**The idea:** the application keeps the files themselves, not only their addresses.

1. Run demo 1 again and wait for the covers to appear in the **Images** tab.
2. Point at the first column: each row has its picture, and the column is called **file**.
3. Press **CSV** and open the export: the **file** column holds the full path of each saved picture.
4. Press **Work folder** in the header: the file manager opens the work folder (`scrapelab` in your home folder unless you chose another). Open `downloads`: there is one folder for this run, named after the table and the time, with the 20 pictures in it. The exports are in `exports` beside it.

**Say:** "Every picture was fetched under the same rules as a page: robots.txt is asked for each file, also on the image server a site keeps its pictures on, and there are limits on how many and how large. The export tells me which file belongs to which row."

**The button:** **Save files**, to the right of the export buttons, does the same for any table that has a column of addresses, for example a table of links to PDF documents. A link that leads to an ordinary web page is skipped, because a page is scraped, not saved.

---

## Demo 8: stop, recipes and history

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

## Demo 9: pick on the page

**The idea:** you do not have to know CSS. Click the part you want, and the application writes the selectors for you.

1. **Page address:** `https://books.toscrape.com/`
2. Under **WHAT TO EXTRACT**, choose **My selectors**. Leave **Each item on the page** and **Fields** empty.
3. Press **Pick on the page**, under the item selector.

**What appears**

- A Chrome window opens on the book list. In the application, the **Live preview** says **Click the part you want in the Chrome window.** and the status bar says **Waiting for you to pick a part of the page**.
- In the Chrome window, move the pointer over the books: the element under it is outlined.

4. In the Chrome window, click any part of the first book: its title, its cover or its price.

**What appears**

- The Chrome window closes.
- **Each item on the page** now holds a selector that matches every book card on the page, `li.col-xs-6.col-sm-4.col-md-3`, and the **Fields** table holds the default fields: `text`, `title`, `link`, `image`, `price_color`, `availability` and `btn_block`. Long selectors are shortened with "…"; point at a cell to read the whole text.
- The log says **The selectors are filled in: 20 parts of the page match. Press Run to scrape them.**

5. **Max pages:** `1`. Press **Run**.

**What appears:** a **Records** tab with 20 rows, one per book, with the fields that were filled in.

**Say:** "I clicked one book, and the application found the whole book card around my click, and every other card like it. While I picked, the click went to the application, not to the page, so no link was followed. The page was checked against robots.txt before Chrome loaded it, as for a run."

To give up, press **Stop**: the Chrome window closes and nothing is filled in.

---

## The same thing without the window

For a terminal demo, from the project folder:

```sh
uv run python main.py --headless https://books.toscrape.com/
uv run python main.py --headless https://books.toscrape.com/ --max-pages 3 --next "li.next a"
uv run python main.py --headless https://www.scrapethissite.com/lessons/
```

The first prints four datasets with 141 rows. The second follows three pages. The third is refused and prints the rule. The terminal version uses the plain download, without Chrome and without saving pictures.

## If something goes differently

| What you see | Why | What to do |
| --- | --- | --- |
| "robots.txt could not be read" | The site did not answer, or you are offline. The application asks nothing of a site whose rules it cannot read. | Check the connection and run again. |
| A run fails and the log says to choose "Fast, no browser" | Chrome could not be started: it is not installed, or its first-run driver download failed. | Install Google Chrome, or choose **Fast, no browser**. |
| The first Chrome run is slow | It downloads the Chrome driver and needs the internet. | Run one page once before recording. |
| No pictures in the Images table, and the status bar says some were skipped | The image server's robots.txt refuses them, they are not served over https, or the page uses more than 8 image servers. | Nothing: the addresses are still in the table. |
| A row has a file but no picture | The file is not a picture the table can draw, for example an SVG drawing. | Nothing: the file is saved and its path is in the row. |
| Fewer rows than written here | The practice sites change now and then. | The demo still works; say the number you see. |
| A run takes long | The pause between pages, and Chrome itself. | Lower **Delay, seconds** to `1`, the shortest allowed, or choose **Fast, no browser**. |
| An address is refused as "another site" | A run stays on the site of the address you typed. | Start from a page on the site you want. |
| Nothing happens after I press **Pick on the page** | The application is waiting for your click in the Chrome window that opened, which may be behind the application's window. | Look at the Chrome window that opened and click the part you want; press **Stop** to give up. |
