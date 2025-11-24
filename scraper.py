from playwright.async_api import async_playwright, Page
import asyncio
from bs4 import BeautifulSoup
import markdownify as md
from typing import Literal
import base64
from weasyprint import HTML
import argparse

DIAGRAM_SELECTOR = 'svg[id^="mermaid"], svg.mermaid'

breadcrumbs = []
seen = set()

list_config = {
    "bulleted": {
        "tag": "ul",
        "class": "notion-bulleted_list-block",
    },
    "numbered": {
        "tag": "ol",
        "class": "notion-numbered_list-block",
    },
}


def list_item_to_li(soup, list_item, list_type: Literal["bulleted", "numbered"]):
    list_tag = list_config[list_type]["tag"]
    list_class = list_config[list_type]["class"]

    # 1. Create a new li tag and set its text to the list item's text
    new_li = soup.new_tag("li")
    new_li.string = list_item.find().find_all(recursive=False)[1].find().text

    # 2. Recursively process the list item's children list items
    all_descendants = list_item.find_all("div", class_=list_class)
    direct_children = [
        child
        for child in all_descendants
        if child.find_parent("div", class_=list_class) == list_item
    ]
    if direct_children:
        nested_ul = soup.new_tag(list_tag)
        new_li.append(nested_ul)
        for child in direct_children:
            nested_li = list_item_to_li(soup, child, list_type)
            nested_ul.append(nested_li)
    return new_li


# TODO: Handle nested lists with both types
def process_lists(soup, list_type: Literal["bulleted", "numbered"]):
    list_tag = list_config[list_type]["tag"]
    list_class = list_config[list_type]["class"]

    # Find outer most lists (root lists)
    list_items = soup.find_all("div", class_=list_class)
    root_list_items = [
        li for li in list_items if li.find_parent("div", class_=list_class) is None
    ]

    # Replace root list items with li tags (potentially nested)
    new_ul = True
    cur_ul = None
    for list_item in root_list_items:
        next_sibling = list_item.find_next_sibling()
        new_li = list_item_to_li(soup, list_item, list_type)

        # Create a new list if needed and remove the old list item
        if new_ul:
            cur_ul = soup.new_tag(list_tag)
            list_item.replace_with(cur_ul)
        else:
            list_item.decompose()

        # Add new list item to the current list
        cur_ul.append(new_li)

        # Check if the next list item is in the same list
        if next_sibling in root_list_items:
            new_ul = False
        else:
            new_ul = True


async def mermaid_to_image(soup, page):
    locator = page.locator(DIAGRAM_SELECTOR)
    count = await locator.count()
    svgs = soup.select(DIAGRAM_SELECTOR)
    for i in range(count):
        # Get the SVG element and wait for it to be attached
        svg_element = locator.nth(i)
        await svg_element.wait_for(state="attached")
        await asyncio.sleep(1)
        max_retries = 30
        for _ in range(max_retries):
            try:
                await svg_element.scroll_into_view_if_needed()
                break
            except Exception:
                await asyncio.sleep(1)

        # Take a screenshot of the SVG
        image_bytes = await svg_element.screenshot()
        b64_string = base64.b64encode(image_bytes).decode("utf-8")
        img_src = f"data:image/png;base64,{b64_string}"

        # Replace the SVG with the screenshot
        new_img = soup.new_tag("img")
        new_img["src"] = img_src
        new_img["alt"] = "Mermaid Diagram"
        new_img["style"] = "max-width: 100%;"
        svgs[i].replace_with(new_img)


async def get_page_html(soup, main_content, page):
    # Process lists
    process_lists(soup, "bulleted")
    process_lists(soup, "numbered")

    # Process diagrams
    await mermaid_to_image(soup, page)

    # Create clean HTML for a single page with breadcrumbs
    page_html = f"""
        <p>Page: {' > '.join(breadcrumbs)}</p>
        {main_content.decode_contents()}
    """
    return page_html


def save_html_to_pdf(html_pages, output_filename):
    """Combine all page HTMLs and save to a single PDF"""
    # Join all pages with a couple newlines
    combined_content = "\n\n".join(html_pages)

    # Wrap in the full HTML template
    clean_html = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <title>Notion Export</title>
        <style>
            @page {{
                size: A4;
                margin: 2cm;
            }}
            body {{
                font-family: 'Helvetica', 'Arial', sans-serif;
                font-size: 12pt;
                line-height: 1.5;
                color: #333;
            }}
            
            /* Handle Notion specific classes simply */
            .notion-text-block {{ margin-bottom: 10px; }}
            .notion-h1-block {{ font-size: 24pt; font-weight: bold; margin-top: 20px; border-bottom: 2px solid #333; }}
            .notion-h2-block {{ font-size: 18pt; font-weight: bold; margin-top: 15px; }}
            .notion-h3-block {{ font-size: 14pt; font-weight: bold; margin-top: 10px; }}
            
            /* Make images fit the page */
            img {{
                max-width: 100%;
                height: auto;
                display: block;
                margin: 20px auto;
                border-radius: 5px;
            }}
            
            /* Table formatting */
            .notion-table-view {{
                width: 100%;
                border-collapse: collapse;
                margin-top: 20px;
            }}
            
            /* Links */
            a {{ color: #0066cc; text-decoration: none; }}
        </style>
    </head>
    <body>
        {combined_content}
    </body>
    </html>
    """

    # Generate the PDF
    HTML(string=clean_html, base_url="https://www.notion.so").write_pdf(output_filename)
    print(f"Saved to {output_filename}")


async def wait(page):
    """
    Waits for the page to stabilize by checking DOM height changes
    rather than network silence.
    """
    # Ensure the core content container exists
    try:
        await page.wait_for_selector("#main", state="visible", timeout=30000)
    except Exception:
        print("   ⚠️ Content selector not found (Page might be empty or restricted)")
        return

    # Scroll to bottom to trigger lazy loading
    await page.evaluate(
        """async () => {
        for (let i = 0; i < document.body.scrollHeight; i += 100) {
            window.scrollTo(0, i);
            await setTimeout(() => {}, 50);
        }
        window.scrollTo(0, document.body.scrollHeight);
    }"""
    )

    # Measure the scrollHeight. If it stays the same for 1 second,
    # we assume the page is done rendering diagrams/images.
    last_height = await page.evaluate("document.body.scrollHeight")
    max_retries = 30
    for _ in range(max_retries):
        await asyncio.sleep(1)
        new_height = await page.evaluate("document.body.scrollHeight")
        if new_height == last_height:
            # Page is stable for 1 second, stop waiting
            break
        else:
            # Height changed (new content loaded), keep waiting
            last_height = new_height


async def scrape_url(page: Page, url: str, max_depth: int, html_pages: list):
    """
    Visits a URL, extracts content from the page and all nested child pages
    """
    if url in seen:
        print(f"Already visited {url}")
        return
    seen.add(url)

    depth = len(breadcrumbs)
    print(f"Scraping {url} at depth {depth}...")
    if depth >= max_depth:
        print(f"Reached max depth of {max_depth} for {url}")
        return

    # Navigate to the URL
    await page.goto(url)
    await wait(page)

    # Extract and parse the HTML content of the page
    soup = BeautifulSoup(await page.content(), "html.parser")
    main_content = soup.find("div", class_="notion-page-content")
    if not main_content:
        main_content = soup.find("main") or soup.body

    breadcrumbs.append(await page.title())
    # Convert page to clean HTML and add to array
    page_html = await get_page_html(soup, main_content, page)
    html_pages.append(page_html)

    # Scrape all child pages
    links = main_content.find_all("a", href=True)
    links = [link["href"].split("?")[0] for link in links]
    child_urls = [f"https://www.notion.so{link}" for link in links if link[0] == "/"]
    for child_url in child_urls:
        await scrape_url(page, child_url, max_depth, html_pages)
    breadcrumbs.pop()


def validate_pdf_filename(filename):
    """Validate that the output filename ends with .pdf"""
    if not filename.endswith(".pdf"):
        raise argparse.ArgumentTypeError(
            f"Output file must have .pdf extension, got: {filename}"
        )
    return filename


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("-u", "--url", type=str, required=True)
    parser.add_argument(
        "-d", "--max-depth", type=int, required=False, default=float("inf")
    )
    parser.add_argument(
        "-o",
        "--output",
        type=validate_pdf_filename,
        required=False,
        default="output.pdf",
    )
    return parser.parse_args()


async def main():
    args = parse_args()

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)
        page = await browser.new_page()
        page.set_default_timeout(30000)

        # Collect all page HTMLs in an array
        html_pages = []
        await scrape_url(page, args.url, args.max_depth, html_pages)

        # After scraping all pages, combine and save to PDF
        if html_pages:
            save_html_to_pdf(html_pages, args.output)

        await browser.close()


asyncio.run(main())
