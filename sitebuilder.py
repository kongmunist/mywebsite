import html as html_lib
import re
import mimetypes
from urllib.parse import quote, unquote, urljoin, urlsplit
from media import ensure_og_thumbnail, image_dimensions, prepare_media

from flask import Flask, render_template, url_for, render_template_string, Markup, \
        redirect,make_response,send_from_directory,abort,request
from flask_flatpages import FlatPages, pygmented_markdown
# from flask_bootstrap import Bootstrap
from flask_frozen import Freezer
from feedgen.feed import FeedGenerator
from bs4 import BeautifulSoup

from datetime import datetime, timedelta
import pytz
import sys
import subprocess as sp
import os
import shutil
import time

# Dec 1 2023 TODO: Add pdf and other static non-image files to the sitemap


# run "python sitebuilder.py build" in shell to build to the build folder
DEBUG = True
FLATPAGES_AUTO_RELOAD = DEBUG
FLATPAGES_EXTENSION = '.md'
FLATPAGES_LEGACY_META_PARSER = True
FREEZER_IGNORE_404_NOT_FOUND = True

# FLATPAGES_ROOT ='/Users/andykong/Library/Mobile Documents/com~apple~CloudDocs/programming/personalwebsite/pages'

app = Flask(__name__)
app.config.from_object(__name__)
pages = FlatPages(app)
freezer = Freezer(app)
#bootstrap = Bootstrap(app)



# FLATPAGES_EXTENSION = '.md'
# app.FLATPAGES_EXTENSION = '.md'
app.config['FLATPAGES_EXTENSION'] = '.md'
print(app.config['FLATPAGES_EXTENSION'])

BASE_URL = "https://andykong.org"
app.jinja_env.globals['BASE_URL'] = BASE_URL

# Former public URLs created by iCloud's duplicate filenames.
LEGACY_BLOG_COPIES = ('alfredworth', 'cgmteardown1', 'highcurrentsource',
                     'infoglobetutorial1', 'infoglobetutorial3', 'pqsda1',
                     'urbanista-teardown')

# Permanent redirects for renamed project hero images so Google Images / external links stay valid.
RENAMED_HERO_IMAGES = (
    ('bigheadcandle/drama.jpg', 'bigheadcandle/full-size-head-candle.jpg'),
    ('bohems/boh_nella_fullhand_hero.jpeg', 'bohems/electroshock-vr-haptics-hand.jpeg'),
    ('eyemuhero_clipped.png', 'eyemu-gaze-imu-smartphone-gestures.png'),
    ('meshcool.png', 'facemesh-3d-face-tracking-demos.png'),
    ('headcandle/hc_hero.jpeg', 'headcandle/3d-printed-head-candles.jpeg'),
    ('holograms/hero.jpeg', 'holograms/laser-hologram-fragments.jpeg'),
    ('implantables/implantables_hero.jpeg', 'implantables/body-powered-implantable-led.jpeg'),
    ('infoglobe_hero.png', 'olympia-infoglobe-pov-display.png'),
    ('magicalbeans/hero.jpg', 'magicalbeans/microwave-water-plant-experiment.jpg'),
    ('meiger_hero.jpg', 'meiger-3d-printed-geiger-counter.jpg'),
)

INDEXNOW_KEY = '7c9e4b2a8f104d65b3e1a9d7c5f0284e'


@app.route(f'/{INDEXNOW_KEY}.txt')
def indexnow_key():
    """Serve the IndexNow verification key file at the site root."""
    response = make_response(INDEXNOW_KEY)
    response.mimetype = 'text/plain'
    return response


@app.route('/_redirects')
def redirects_manifest():
    """Freeze Cloudflare Pages' redirect rules alongside the HTML output."""
    rules = []
    for title in LEGACY_BLOG_COPIES:
        # Do not register removed URLs with Frozen-Flask's url_for discovery.
        source = '/blog/' + quote(title + ' 2', safe='') + '/'
        destination = url_for('blog', title=title)
        rules.extend(f'{path} {destination} 301' for path in (source, source.rstrip('/')))
    for old_img, new_img in RENAMED_HERO_IMAGES:
        rules.append(f'/static/{old_img} /static/{new_img} 301')
    response = make_response('\n'.join(rules) + '\n')
    response.mimetype = 'text/plain'
    return response


@app.route('/_headers')
def headers_manifest():
    """Freeze Cloudflare Pages' response headers for preview noindex and asset caching."""
    body = (
        'https://andykong-org.pages.dev/*\n'
        '  X-Robots-Tag: noindex\n'
        '\n'
        'https://*.andykong-org.pages.dev/*\n'
        '  X-Robots-Tag: noindex\n'
        '\n'
        '/static/*\n'
        '  Cache-Control: public, max-age=604800, stale-while-revalidate=86400\n'
    )
    response = make_response(body)
    response.mimetype = 'text/plain'
    return response


def canonical_url(path=None):
    """Use the routed path and one consistent encoding everywhere."""
    if path is None:
        if request.endpoint == 'cwang':
            path = url_for('project', project='catherinewang')
        elif request.endpoint == 'tag' and request.view_args and 'tag' in request.view_args:
            path = url_for('tag', tag=request.view_args['tag'].lower())
        else:
            path = request.path
    return BASE_URL + quote(unquote(path), safe='/')


app.jinja_env.globals['canonical_url'] = canonical_url


@app.after_request
def prepare_page_media(response):
    if request.endpoint != 'static' and response.mimetype == 'text/html':
        response.set_data(prepare_media(response.get_data(as_text=True), app.static_folder, BASE_URL))
    return response


@app.errorhandler(404)
def not_found(error):
    return render_template('404.html'), 404


@app.route('/404.html')
def not_found_document():
    # Frozen-Flask needs a successful route to produce the static host's 404 file.
    return render_template('404.html')


def _resolve_local_image(source):
    if not source:
        return None
    parsed = urlsplit(source)
    if parsed.scheme or parsed.netloc:
        if parsed.netloc != urlsplit(BASE_URL).netloc:
            return None
    filename = unquote(parsed.path)
    if filename.startswith('/static/'):
        filename = filename[len('/static/'):]
    filename = filename.lstrip('/')
    image_type = mimetypes.guess_type(filename)[0]
    if image_type not in ('image/jpeg', 'image/png', 'image/gif', 'image/webp'):
        return None
    full_path = os.path.join(app.static_folder, filename)
    if not os.path.isfile(full_path):
        return None
    dims = image_dimensions(full_path)
    return (filename, image_type, dims)


def _clean_text(value):
    return ' '.join(BeautifulSoup(str(value), 'lxml').get_text().split())


def social_preview(page=None, title=None, description=None):
    """Keep HTML, Open Graph, Twitter, and ImageObject metadata in sync for every page."""
    default_description = "Projects, experiments, and writing by Andy Kong, building sensors to better understand the mind and body."
    tag_name = ((request.view_args or {}).get('tag') or '').lower()
    route_metadata = {
        'mainproject': ('Projects', 'Sensors, biosensing hardware, human-computer interaction, and other projects by Andy Kong.'),
        'now': ('Now', 'Where Andy Kong is living and what he is working on now, with updates from past chapters.'),
        'maintag': ('Blog tags', 'Browse Andy Kong\'s writing and project logs by topic.'),
        'tag': ("Posts tagged '{}'".format(tag_name), 'Writing and project logs by Andy Kong on this topic.'),
        'friends': ('Friends', 'A page dedicated to Andy Kong\'s friends.'),
        'vday2020': ("Happy Valentine's Day", 'A Valentine\'s Day page by Andy Kong.'),
    }
    route_title, route_description = route_metadata.get(request.endpoint, ('Andy Kong', default_description))
    default_filename = 'holograms/laser-hologram-fragments.jpeg'
    default_og = ensure_og_thumbnail(app.static_folder, default_filename)
    og_rel, og_mime, og_w, og_h = default_og if default_og else (default_filename, 'image/jpeg', 959, 959)
    preview = {
        'title': title or route_title,
        'description': description or route_description,
        'url': canonical_url(),
        'type': 'website',
        'image': BASE_URL + url_for('static', filename=og_rel),
        'image_alt': 'Green and yellow laser hologram fragments held in Andy Kong\'s hand',
        'image_type': og_mime,
        'image_width': og_w,
        'image_height': og_h,
        'page_images': [],
    }
    if page is not None:
        preview['title'] = page.meta.get('title') or preview['title']
        preview['description'] = page.meta.get('snippet') or page.meta.get('description') or preview['description']
        if page.meta.get('label') in ('blog', 'log', 'project'):
            preview['type'] = 'article'
            preview['published'] = page.meta['date'].isoformat()
            preview['tags'] = page.meta.get('tags', [])

        # Collect structured ImageObjects (full-resolution on-page URLs) for Google Images JSON-LD.
        seen_schema_files = set()
        schema_candidates = []
        if page.meta.get('pic'):
            schema_candidates.append((page.meta.get('pic'), f"{preview['title']}: {preview['description']}"))
        parsed_imgs = []
        for img in BeautifulSoup(page.html, 'lxml').find_all('img', src=True):
            alt_text = _clean_text(img.get('alt') or '')
            parsed_imgs.append((img['src'], alt_text or preview['title']))
            schema_candidates.append((img['src'], alt_text))

        for source, caption in schema_candidates:
            resolved = _resolve_local_image(source)
            if not resolved:
                continue
            fname, _mime, dims = resolved
            if fname in seen_schema_files:
                continue
            seen_schema_files.add(fname)
            img_obj = {
                '@type': 'ImageObject',
                'url': BASE_URL + url_for('static', filename=fname),
            }
            if dims and all(v > 0 for v in dims):
                img_obj['width'] = int(dims[0])
                img_obj['height'] = int(dims[1])
            clean_cap = _clean_text(caption) if caption else ''
            if clean_cap:
                img_obj['caption'] = clean_cap
            preview['page_images'].append(img_obj)

        # Choose the best OG image: explicit ogimage -> project pic -> best-sized content image.
        chosen = None
        for explicit_source in (page.meta.get('ogimage'), page.meta.get('pic')):
            resolved = _resolve_local_image(explicit_source)
            if resolved:
                chosen = (resolved[0], preview['title'])
                break

        if chosen is None:
            resolved_content = []
            for source, alt in parsed_imgs:
                resolved = _resolve_local_image(source)
                if resolved:
                    resolved_content.append((resolved[0], resolved[1], resolved[2], alt))
            # Pass 1: first well-proportioned static image suitable for social cards.
            for fname, mime, dims, alt in resolved_content:
                if mime != 'image/gif' and dims and dims[0] >= 400 and dims[1] >= 200:
                    ratio = dims[0] / dims[1]
                    if 0.4 <= ratio <= 3.0:
                        chosen = (fname, alt)
                        break
            # Pass 2: largest non-GIF image by pixel area.
            if chosen is None:
                non_gifs = [c for c in resolved_content if c[1] != 'image/gif' and c[2]]
                if non_gifs:
                    best = max(non_gifs, key=lambda c: c[2][0] * c[2][1])
                    chosen = (best[0], best[3])
            # Pass 3: any valid local image (GIFs get converted to a static JPEG thumbnail).
            if chosen is None and resolved_content:
                chosen = (resolved_content[0][0], resolved_content[0][3])

        if chosen is not None:
            fname, alt = chosen
            og_info = ensure_og_thumbnail(app.static_folder, fname)
            if og_info:
                og_rel, og_mime, og_w, og_h = og_info
                preview.update(
                    image=BASE_URL + url_for('static', filename=og_rel),
                    image_alt=alt,
                    image_type=og_mime,
                    image_width=og_w,
                    image_height=og_h,
                )

    for field in ('title', 'description', 'image_alt'):
        preview[field] = _clean_text(preview[field])
    return preview


app.jinja_env.globals['social_preview'] = social_preview


def page_tags(page):
    return page.meta.get('tags', [])


def is_wip(page):
    return 'wip' in page_tags(page)


def is_blog_or_log(page):
    return page.meta.get('label') in ('blog', 'log')


def is_public_blog_or_log(page):
    return is_blog_or_log(page) and not is_wip(page)


def is_agent_blog_post(page):
    return is_public_blog_or_log(page) and 'agent-blog' in [tag.lower() for tag in page_tags(page)]


def is_public_project(page):
    return page.meta.get('label') == 'project' and not is_wip(page)


def clean_freezer_destination():
    destination = app.config.get("FREEZER_DESTINATION", "build")
    if os.path.isdir(destination):
        shutil.rmtree(destination)


## Solution to redirect URLs that end with / to the same URL without the /
# From https://stackoverflow.com/questions/25494223/redirecting-urls-that-end-with-a-slash-in-flask
# app.url_map.strict_slashes = True
# @app.before_request
# def clear_trailing():
#     from flask import redirect, request
#
#     rp = request.path
#     if rp != '/' and rp.endswith('/'):
#         return redirect(rp[:-1])


# Allows markdown to do flask functions before the site's HTML renders. INTEGRAL. SO IMPORTANT.
def prerender_jinja(text):
    prerendered_body = render_template_string(Markup(text))
    # print("PR Body", type(prerendered_body), prerendered_body)
    # pygmented_markdown converts the ~[]() syntax into actual html
    # print("pyg body", type(pygmented_markdown(prerendered_body)), pygmented_markdown(prerendered_body))

    # Add name to all h1s and h2s, use that as the id for the table of contents
    page = BeautifulSoup(pygmented_markdown(prerendered_body),features="lxml")
    for h1 in page.find_all("h1"):
        tmph1 = re.sub(r'[^\w\s]', '', h1.text)
        tmph1 = tmph1.strip().lower().replace(" ", "-")
        h1["id"] = tmph1
    for h2 in page.find_all("h2"):
        tmph2 = re.sub(r'[^\w\s]', '', h2.text)
        tmph2 = tmph2.strip().lower().replace(" ", "-")
        h2["id"] = tmph2
    return page.body.decode_contents() if page.body else str(page)
    # return pygmented_markdown(prerendered_body)
app.config['FLATPAGES_HTML_RENDERER'] = prerender_jinja

def dateconvert(str):
    return str.strftime("%B %-d, %Y") # Andy, if you read this in the future, -d is said not to be portable between OSs, and on windows # might work instead. Otherwise we go back to dates with leading zeros
app.jinja_env.globals.update(dateconvert=dateconvert)

@app.context_processor
def utility_processor():
    def add_pic(filename, captionalt, center=True, width=100, alt=""):
        # Explicit alt= overrides the caption for the img alt attribute (with HTML stripped);
        # otherwise a non-empty captionalt is used for both visible figcaption and alt.
        caption_body = ''
        if len(captionalt.strip()) > 0:
            rendered = BeautifulSoup(pygmented_markdown(captionalt), 'lxml')
            if rendered.body:
                children = [c for c in rendered.body.contents if str(c).strip()]
                if len(children) == 1 and getattr(children[0], 'name', None) == 'p':
                    caption_body = children[0].decode_contents()
                else:
                    caption_body = rendered.body.decode_contents()
            else:
                caption_body = captionalt

        raw_alt = alt if len(alt.strip()) > 0 else caption_body
        clean_alt = html_lib.escape(_clean_text(raw_alt), quote=True)
        src_url = url_for("static", filename=filename)
        class_attr = ' class="addpic"' if center else ''
        img_tag = f'<img{class_attr} alt="{clean_alt}" src="{src_url}" />'

        if caption_body:
            caption_html = f'<figcaption class="caption"> {caption_body} </figcaption>'
            return Markup(f'<figure class="addpic-figure">{caption_html}\n{img_tag}</figure>')
        return Markup(f'<figure class="addpic-figure">{img_tag}</figure>')

    def add_vid(filename, width="75%", speed=1.0, autoplay=False):
        srcName = " src=\"{{url_for(\"static\", filename=\"%s\")}}\"" % filename
        srcName = render_template_string(srcName)
        fString = ""
        fString += "<video width=\"%s\" controls" % width
        fString += srcName
        fString += " style=\"display: block; margin-left: auto; margin-right: auto;\""
        if speed != 1.0:
            fString += " onloadstart=\"this.playbackRate=%s;\"" % speed
        if autoplay:
            fString += " autoplay"
        fString += ">" + "</video>"
        return Markup(fString)

    def tableofcontents(filename):
        # print(filename, type(filename))
        curPage = f"pages/{filename}"
        curPageText = open(curPage, "r").read()
        # print(curPageText)
        # print(os.path.exists(yes))

        # Get all H1s with start at the beginning of the line
        h1s = re.findall(r"^# (.*)", curPageText, re.MULTILINE)
        print(h1s)


        # get all h2s
        h2s = re.findall(r"^## (.*)", curPageText, re.MULTILINE)
        print(h2s)

        # figure out where the h1s and h2s are in the text
        h1locs = [curPageText.find(x) for x in h1s]
        h2locs = [curPageText.find(x) for x in h2s]
        print(h1locs)
        print(h2locs)

        # Determine which h1 all the h2s belong to
        h2sUnderH1 = []
        for i in range(len(h1locs)):
            # get all h2s that are between the current h1 and the next h1
            if i == len(h1locs) - 1:
                h2sUnderH1.append([x for x in h2s if h2locs[h2s.index(x)] > h1locs[i]])
            else:
                h2sUnderH1.append([x for x in h2s if h2locs[h2s.index(x)] > h1locs[i] and h2locs[h2s.index(x)] < h1locs[i+1]])
        print(h2sUnderH1)



        # These are the headers in the TOC. TOC will be an enumerated list
        toc = "<div class='toc'>"
        toc += "<h2 style='margin:0px;'>Table of Contents</h2>"
        # toc += "<ol>\n"
        if len(h1s) == 0:
            for i,h2 in enumerate(h2s):
                h2link = re.sub(r'[^\w\s]', '', h2)
                h2link = h2link.strip().lower().replace(" ", "-")
                toc += f"{i+1}. <a href=\"#{h2link}\">{h2}</a><br>"
        for i,h1 in enumerate(h1s):
            # remove all punc except spaces
            h1link = re.sub(r'[^\w\s]', '', h1)
            h1link = h1link.strip().lower().replace(" ", "-")
            # Create link
            toc += f"{i+1}. <a href=\"#{h1link}\">{h1}</a><br>"

            # Add h2s
            if len(h2sUnderH1[i]) > 0:
                # toc += "<ol style='margin-bottom: 0px;'>"
                # for h2 in h2sUnderH1[i]:
                #     h2link = re.sub(r'[^\w\s]', '', h2)
                #     h2link = h2link.strip().lower().replace(" ", "-")
                #     toc += f"<li><a href=\"#{h2link}\">{h2}</a></li>"
                # toc += "</ol>"
                for j,h2 in enumerate(h2sUnderH1[i]):
                    h2link = re.sub(r'[^\w\s]', '', h2)
                    h2link = h2link.strip().lower().replace(" ", "-")
                    toc += f"&emsp;&emsp; {i+1}.{j+1} <a href=\"#{h2link}\">{h2}</a><br>"

        # toc += "</ol>\n"
        toc += "</div>"
        toc += "\n<hr>\n"

        return Markup(toc)

    return dict(add_pic=add_pic, add_vid=add_vid, tableofcontents=tableofcontents)
    # return dict(add_pic=add_pic, add_vid=add_vid)

###################### Flask setup functions ##############################
@app.route("/")
def index():
    # return redirect("projects") #render_template('index.html', pages=pages)
    print("about me + projects main page")
    projPages = [p for p in pages if is_public_project(p)]

    projPages = [(x.meta.get('date'), x) for x in projPages]
    projPages.sort(reverse=True, key=lambda x: x[0])

    # filter out projects that are in the future
    today = datetime.date(datetime.now()) + timedelta(days=1)
    projPages = filter(lambda x: x[0] < today, projPages)

    # Extract out the pages only
    projPages = [x[1] for x in projPages]

    return render_template('main.html', pages = projPages)


@app.route("/robots.txt")
def robots():
    body = "User-agent: *\nAllow: /\n\nSitemap: https://andykong.org/sitemap.xml\n"
    response = make_response(body)
    response.headers["Content-Type"] = "text/plain"
    return response


@app.route("/sitemap.xml")
def sitemap():
    blogPosts = [p for p in pages if is_public_blog_or_log(p)]
    projPosts = [p for p in pages if is_public_project(p)]


    # Remove projects whose date is in the future
    today = datetime.date(datetime.now())
    projPosts = filter(lambda x: x['date'] <= today, projPosts)
    posts = list(blogPosts) + list(projPosts)
    posts.sort(reverse=True, key=lambda x: x['date'])

    # Add images to sitemap (deduplicated per page)
    for i,post in enumerate(posts):
        ims = [unquote(urlsplit(img['src']).path[len('/static/'):])
               for img in BeautifulSoup(post.html, 'lxml').find_all('img', src=True)
               if urlsplit(img['src']).path.startswith('/static/')]
        # Include project hero pic when it's an image
        pic = post.meta.get('pic')
        if post.meta.get('label') == 'project' and pic and not pic.endswith(('.mp4', '.mov')):
            ims.append(pic)
        post.meta['images'] = list(dict.fromkeys(ims))

    home_images = ['meiceland1.jpg']
    now_entries = [x.split("\n") for x in open(os.path.join(app.root_path, "pages", "now.md"), "r").read().split("\n\n")][1:]
    now_images = list(dict.fromkeys(entry[0][7:].strip() for entry in now_entries if entry and entry[0][7:].strip()))

    temp = render_template("sitemap.xml", posts=posts, baseURL=BASE_URL,
                           home_images=home_images, now_images=now_images)
    response = make_response(temp)
    response.headers["Content-Type"] = "application/xml"

    return response

@app.route("/rss.xml")
def rss():
    print("rss page")

    # Get public blog and log pages
    blogPages = [p for p in pages if is_public_blog_or_log(p)]
    blogPages = [(x.meta.get('date'), x) for x in blogPages]
    blogPages.sort(reverse=True, key=lambda x: x[0])
    blogPages = [x[1] for x in blogPages]

    # Create Feed generator
    fg = FeedGenerator()
    fg.title("Andy Kong's Blog")
    fg.description('Thoughts and Work')
    fg.link(href=BASE_URL)
    fg.link(href=BASE_URL + url_for('rss'), rel='self')

    for article in blogPages:  # get_news() returns a list of articles from somewhere
        article_url = BASE_URL + url_for('blog', title=article.path.split('/', 1)[1])
        rss_soup = BeautifulSoup(article.html, 'lxml')
        for tag_el in rss_soup.find_all(src=True):
            tag_el['src'] = urljoin(article_url, tag_el['src'])
        for tag_el in rss_soup.find_all(href=True):
            href = tag_el['href']
            if not href.startswith('#') and not href.startswith('mailto:'):
                tag_el['href'] = urljoin(article_url, href)
        rss_html = rss_soup.body.decode_contents() if rss_soup.body else str(rss_soup)
        fe = fg.add_entry(order='append')
        fe.title(article.meta['title'])
        fe.link(href=article_url)
        fe.guid(article_url, permalink=True)
        fe.content(rss_html, type='CDATA')
        fe.description(article.meta['snippet'], isSummary=True)
        fe.author(name="Andy Kong")
        dt = datetime.combine(article.meta['date'], datetime.min.time())
        timezone = pytz.timezone('America/New_York')
        fe.pubDate(timezone.localize(dt))

    response = make_response(fg.rss_str(pretty=True))
    response.headers.set('Content-Type', 'application/xml')

    return response


@app.route("/now/")
def now():
    print("now page") # parse pages from static/now.md
    entries = [x.split("\n") for x in open(os.path.join(app.root_path, "pages", "now.md"), "r").read().split("\n\n")]
    entries = entries[1:] # skip label
    parsedEntries = []
    for entry in entries:
        parsedEntries.append([])
        for i in range(4): # image, place, start, endat
            parsedEntries[-1].append(entry[i][7:]) 
        for i in range(4, len(entry)): 
            parsedEntries[-1].append(pygmented_markdown(entry[i][2:]))
    return render_template('about.html', startEntry=parsedEntries[0], pastEntries=parsedEntries[1:])


@app.route("/blog/")
def mainblog():
    print("main blog page")
    blogPages = [p for p in pages if is_public_blog_or_log(p) and not is_agent_blog_post(p)]
    blogPages = [(x.meta.get('date'), x) for x in blogPages]

    blogPages.sort(reverse=True, key= lambda x: x[0])
    blogPages=[x[1] for x in blogPages]
    for page in blogPages:
        page.meta['len'] = len(page.body.split(" "))
    return render_template(
        'blogmain.html',
        page=[],
        pages=blogPages,
        meta_description="Human-written notes, experiments, and project logs",
        page_title="HBlog",
        heading="HBlog",
        description="Human-written notes, experiments, teardowns, and project logs.",
    )


@app.route("/agent-blog/")
def agentblog():
    print("agent blog page")
    agentPages = [p for p in pages if is_agent_blog_post(p)]
    agentPages = [(x.meta.get('date'), x) for x in agentPages]

    agentPages.sort(reverse=True, key= lambda x: x[0])
    agentPages=[x[1] for x in agentPages]
    for page in agentPages:
        page.meta['len'] = len(page.body.split(" "))
    return render_template(
        'blogmain.html',
        page=[],
        pages=agentPages,
        meta_description="Agent-written posts about useful things",
        page_title="ABlog",
        heading="ABlog",
        description="Agent-written posts about useful tools, workflows, and findings.",
        empty_message="No ABlog posts yet.",
    )

@app.route("/blog/<string:title>/")
def blog(title):
    print("blog page " + title)
    if title.endswith(' 2') and title[:-2] in LEGACY_BLOG_COPIES:
        return redirect(url_for('blog', title=title[:-2]), code=301)
    page = [pages.get("blog/" + title)]
    blogPages = [p for p in pages if is_public_blog_or_log(p)]

    if page[0] is None or not is_public_blog_or_log(page[0]):
        abort(404)

    return render_template('blog.html', page=page, pages=blogPages)


@app.route('/tagged/')
def maintag():
    print("main tagged page")
    listPages = set()
    numPages = dict()

    allTag = []
    # For all blog posts,
    for p in pages:
        if is_public_blog_or_log(p):
            for t in page_tags(p):
                tl = t.lower()
                listPages.add(tl)
                numPages[tl] = numPages.get(tl, 0) + 1
                allTag.append(tl)

    listPages = sorted(list(listPages))
    numPages = [numPages[x] for x in listPages]
    return render_template('tagmain.html', pages=listPages, num_per_tag=numPages, noindex=True)

@app.route('/tagged/<string:tag>/')
def tag(tag):
    print("tag " + tag)
    tl = tag.lower()
    tagged = [
        p for p in pages
        if is_public_blog_or_log(p) and tl in [x.lower() for x in page_tags(p)]
    ]

    if len(tagged) == 0:
        abort(404)
    return render_template('tag.html', pages=tagged, tag=tl, noindex=True)


@app.route('/projects/')
def mainproject():
    print("main project page")
    projPages = [p for p in pages if is_public_project(p)]
    projPages = [(x.meta.get('date'), x) for x in projPages]
    projPages.sort(reverse=True, key=lambda x: x[0])

    # filter out projects that are in the future
    today = datetime.date(datetime.now()) + timedelta(days=1)
    projPages = filter(lambda x: x[0] < today, projPages)

    # take just page
    projPages = [x[1] for x in projPages]

    return render_template('projectsmain.html', pages = projPages)

@app.route('/projects/<string:project>/')
def project(project):
    print("project " + project)
    # if project == "facemeshdemos":
    #     return redirect(url_for("static", filename="FaceMeshMedium/index.html"))

    if project == "chargerless":
        abort(404)

    page = [pages.get("projects/" + project)]

    if page[0] is None or not is_public_project(page[0]):
        abort(404)

    return render_template('projects.html', page = page[0])

@app.route('/cwang/')
def cwang():
    print("cwang")
    page = [pages.get("projects/catherinewang")]

    if page[0] is None or not is_public_project(page[0]):
        abort(404)
    return render_template('projects.html', page = page[0])


# Serving another website as a suburl from flask
@app.route("/tester/")
def tester():
    print("tester")
    # url =
    # return render_template(url_for("static", filename=url)) # template not found
    # return send_from_directory("static", url) # url_for("static", filename=url)) # static resources not loaded properly
    return redirect(url_for("static", filename="FaceMeshMedium/index.html")) # works, but now I have to add index.html to the url

@app.route("/friends/")
def friends():
    print("friends")
    return render_template("friends.html")

@app.route("/vday2020/")
def vday2020():
    print("vday2020")
    return render_template("vday2020.html")

@app.route("/leavingzurich/")
def leavingzurich():
    print("leavingzurich")
    return render_template("leavingzurich.html")

@app.route('/<path:path>/')
def page(path):
    print("page " + path)
    page = pages.get_or_404(path)
    return render_template('page.html', page=page)

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "build":
        # Builds the website into a static site and runs "firebase deploy" to update the site
        if len(sys.argv) > 2 and sys.argv[2] == "local":
            # turn off DEBUG
            DEBUG = False

            # Download all files in the static folder
            for icloud_file in [x for x in os.listdir("static/") if ".icloud" in x]:
                os.system("brctl download static/" + icloud_file)

            # wait for them to download
            print("waiting for static resources to download from icloud", end="")
            while (len([x for x in os.listdir("static/") if ".icloud" in x]) > 0):
                time.sleep(2)
                print(".", end="")


            # PLEASE DO NOT RUN "python sitebuilder.py build local" IF YOU ARE NOT ON ANDY'S MAC
            app.config["FREEZER_DESTINATION"] = "andykong.org/public"
            clean_freezer_destination()
            freezer.freeze()

            # Push everything to github
            os.system("git stage -A")
            os.system("git commit -m \"blog update " + time.ctime() + "\"")
            os.system("git push origin master")

            # Deploy build file to firebase — effective 10/4 no more firebase.
            # os.system("(cd andykong.org && firebase deploy)")
        else:
            clean_freezer_destination()
            freezer.freeze()
    else:
        app.run(port=8001, debug=True)

