from flask import Flask, request, send_from_directory, jsonify, abort, request, Response
import requests
import os
from datetime import datetime, timezone, timedelta 
from html import escape
import locale
import time 
from urllib.parse import urlparse

app = Flask(__name__)

ICON_DIR = "static/weather/55x45"
OVERVIEW_JSON_PATH = "overview.json"

icon_map = {
    "1": "31", "2": "31", "3": "26", "4": "26", "5": "29", "6": "26", "7": "27", "8": "19", "9": "20b",
    "10": "40", "11": "5b", "12": "11b", "13": "1", "14": "1b", "15": "1", "16": "40", "17": "20",
    "18": "20b", "19": "20c", "20": "5", "21": "7", "22": "5b", "23": "20b", "24": "19b", "25": "19c",
    "26": "31", "27": "17", "28": "31b", "29": "31b", "30": "27b", "31": "29b", "32": "23", "33": "34_33",
    "34": "34_33", "35": "25b", "36": "40", "37": "1", "38": "1b", "39": "12", "40": "12b", "41": "43",
    "42": "44", "43": "43", "44": "44", "50": "40"
}

def filetime_next_10_days():
    now = datetime.utcnow()
    return [
        now.replace(hour=6, minute=0, second=0, microsecond=0) + timedelta(days=i)
        for i in range(10)
    ]

@app.route('/appex/PhoneInApp/OverviewData', methods=["GET", "POST"])
def get_weather_overview_wp81():
    lat = request.args.get("latitude")
    lon = request.args.get("longitude")
    unit = request.args.get("tempUnit", "metric")
    appid = request.args.get("appid")
    formcode = request.args.get("formcode")

    if not all([lat, lon, appid, formcode]):
        return "Missing required parameters", 400

    try:
        lat = float(lat)
        lon = float(lon)

        session = requests.Session()
        session.trust_env = False
        session.proxies = {}

        msn_api_url = "https://assets.msn.com/service/weather/overview"
        params = {
            "apiKey": "j5i4gDqHL6nGYwx5wi5kRhXjtf2c5qgFX9fzfk0TOo",
            "lat": lat,
            "lon": lon,
            "units": unit,
            "user": "m-31438E9A21C9613A37BC9B2C209E6070",
            "includeWeatherTrends": "true",
            "includeCalendar": "false",
            "days": 30,
            "locale": "pt-BR",
            "weatherTrendsScenarios": "TemperatureTrend,OverviewSummary,Summary,ClimateSummary",
        }

        response = session.get(msn_api_url, params=params, timeout=10, verify=False)
        response.raise_for_status()
        data = response.json()

        weather_data = data.get("value", [{}])[0]
        responses = weather_data.get("responses", [])
        if not responses:
            return "No responses in data", 500

        weather = responses[0].get("weather", [{}])[0]
        current = weather.get("current", {})
        forecast = weather.get("forecast", {})
        days = forecast.get("days", [])

        location = weather.get("location", {}).get("name", "Unknown")
        temperature = current.get("temp", 0)
        feels_like = current.get("feels", 0)
        condition = current.get("cap", "N/A").capitalize()
        wind_speed = current.get("windSpd", 0)
        wind_dir = current.get("windDir", "N/A")
        humidity = current.get("rh", 0)
        pressure = current.get("baro", 0)
        visibility = current.get("vis", 0)
        skycode = str(current.get("icon", "na"))
        icon_filename = icon_map.get(skycode, "na")
        icon_url = f"/s/weather/55x45/{icon_filename}.png"

        local_icon_path = os.path.join(ICON_DIR, f"{icon_filename}.png")
        if not os.path.exists(local_icon_path):
            try:
                os.makedirs(ICON_DIR, exist_ok=True)
                icon_online = f"https://assets.msn.com/weather/icons/{skycode}"
                r = session.get(icon_online)
                if r.ok:
                    with open(local_icon_path, "wb") as f:
                        f.write(r.content)
            except Exception as e:
                print(f"Failed to download icon {skycode}: {e}")

        with open(OVERVIEW_JSON_PATH, "r", encoding="utf-8") as f:
            overview = f.read()

        replacements = {
            "{location}": location,
            "{current_temp}": round(temperature),
            "{feels_like}": round(feels_like),
            "{icon_url}": icon_url,
            "{icon_code}": icon_filename,
            "{condition}": condition,
            "{wind_speed}": round(wind_speed),
            "{wind_dir}": wind_dir,
            "{humidity}": humidity,
            "{pressure}": pressure,
            "{visibility}": visibility,
        }

        seen_dates = set()
        filetimes = filetime_next_10_days()
        day_index = 1

        for day in days:
            hourly = day.get("hourly", [])
            if not hourly:
                continue

            first_hour = hourly[0]
            dt = datetime.fromisoformat(first_hour.get("valid", ""))
            date_key = dt.date()
            if date_key in seen_dates:
                continue

            seen_dates.add(date_key)
            temps = [h.get("temp", 0) for h in hourly]
            high = max(temps) if temps else 0
            low = min(temps) if temps else 0
            icon_id = str(first_hour.get("icon", "na"))
            mapped_icon = icon_map.get(icon_id, "na")
            cap = first_hour.get("cap", "N/A").capitalize()
            precip = first_hour.get("precip", 0)

            replacements.update({
                f"{{date_time{day_index}}}": filetimes[day_index - 1].strftime("%Y-%m-%dT%H:%M:%SZ"),
                f"{{temphigh{day_index}}}": round(high),
                f"{{templow{day_index}}}": round(low),
                f"{{icon_url{day_index}}}": f"/s/weather/89x89/{mapped_icon}.png",
                f"{{icon_code{day_index}}}": mapped_icon,
                f"{{condition{day_index}}}": cap,
                f"{{precip{day_index}}}": precip
            })

            day_index += 1
            if day_index > 10:
                break

        for key, val in replacements.items():
            overview = overview.replace(key, str(val))

        return app.response_class(overview, content_type="application/json")

    except Exception as e:
        import traceback
        traceback.print_exc()
        return f"Error: {e}", 500

# Read msnnewsinterestids.txt into a dict {lang_code: interest_id}
def load_interest_ids(filename="msnnewsinterestids.txt"):
    ids = {}
    if not os.path.exists(filename):
        print(f"❌ File not found: {filename}")
        return ids
    with open(filename, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or ',' not in line:
                continue
            lang, interest_id = line.split(",", 1)
            lang = lang.strip().lower()
            interest_id = interest_id.strip()
            if lang and interest_id:
                ids[lang] = interest_id
    return ids

# Detect system language code in format xx-xx (like pt-br, en-us)
def get_system_lang():
    lang = locale.getdefaultlocale()[0]  # returns e.g. 'pt_BR'
    if not lang:
        return "en-us"
    lang = lang.lower().replace('_', '-')
    return lang

# Fetch the interest ID from the file based on detected lang or fallback
def get_interest_id_and_lang():
    ids = load_interest_ids()
    sys_lang = get_system_lang()
    if sys_lang in ids:
        return sys_lang, ids[sys_lang]
    # fallback tries first two letters
    base_lang = sys_lang[:2]
    for key in ids:
        if key.startswith(base_lang):
            return key, ids[key]
    # fallback to en-us or first entry
    if "en-us" in ids:
        return "en-us", ids["en-us"]
    if ids:
        # just pick first available
        first_lang = list(ids.keys())[0]
        return first_lang, ids[first_lang]
    return "en-us", None

# Feed logic: fetch MSN feed using interestId and lang, download images
def fetch_articles(lang_code=None, interest_id=None):
    if not lang_code or not interest_id:
        lang_code, interest_id = get_interest_id_and_lang()

    activity_id = "EAEF7148-7FB2-4BF9-9B17-5BDE633C2FB0"  # Static for now

    fallback = {
        "text1": "Whoops! Looks like MSN didnt support your language code", "text2": "MSN did not support your language code or retiled errored out", "text3": ":(", "text4": "Edit retiled (or the txt file) using IDLE", "text5": "Unsupported lang. code", "text6": "Unsupported language code or msn errored out", "text7": "",
        "img_url": "http://i0.wp.com/techsummit.tech/wp-content/uploads/2024/07/DpiAwkGX4AA34TQ.jpg", "img_url2": "http://i0.wp.com/techsummit.tech/wp-content/uploads/2024/07/DpiAwkGX4AA34TQ.jpg"
    }

    if not interest_id:
        return {"text1": "Retiled - Language or interest id not supported by MSN.", "text2": "Interest ID not supported by MSN or not found for your language code.", **fallback}, lang_code

    feed_url = (
        f"https://assets.msn.com/service/news/feed/pages/channelfeed?"
        f"InterestIds={interest_id}&activityId=38A085DC-3C51-41B7-A36F-19030D0F56A8&apikey=0QfOX3Vn51YCzitbLaRkTTBadtWpgTN8NZLW0C1SEM"
        f"&cm={lang_code}&it=web&memory=8&scn=ANON&timeOut=2000"
        f"&user=m-34A774597D1663DF1D1961B87CD862F5"
    )

    try:
        r = requests.get(feed_url, timeout=5, verify=False)
        data = r.json()
        cards = data['sections'][0]['cards']

        texts = [card.get("title", "Sem título") for card in cards[:8]]
        image_urls = [img["url"] for card in cards if "images" in card for img in card["images"]][:2]
        local_images = [download_image(url) for url in image_urls]

        result = {
            f"text{i+1}": escape(texts[i]) if i < len(texts) else ""
            for i in range(7)
        }
        result["img_url"] = escape(local_images[0]) if len(local_images) > 0 else ""
        result["img_url2"] = escape(local_images[1]) if len(local_images) > 1 else ""

        return result, lang_code

    except Exception as e:
        print(f"❌ Error fetching articles: {e}")
        return {"text1": "Erro", "text2": "Falha ao obter feed", **fallback}, lang_code

# Serve cached images
@app.route("/bing_images/<filename>")
def serve_image(filename):
    return send_from_directory(IMAGE_FOLDER, filename)

# Tile endpoints using fetched articles, dynamic language and interest ID
@app.route("/cgtile/v1/<lang>/News/Today.xml")
def tile_today(lang):
    c, lang_code = fetch_articles(lang_code=lang.lower())

    xml = f"""<tile>
<visual version="2" lang="{lang_code}">
  <binding template="TileSquare150x150PeekImageAndText01">
    <image id="1" src="{c['img_url']}" alt=""/>
    <text id="1">{c['text1']}</text>
  </binding>
  <binding template="TileWide310x150PeekImage04">
    <image id="1" src="{c['img_url']}" alt=""/>
    <text id="1">{c['text1']}</text>
  </binding>
</visual>
</tile>"""
    return Response(xml, mimetype='application/xml')

# Route for /cg/v7/<lang>/news/today.js
def load_interest_ids(filename="msnnewsinterestids.txt"):
    ids = {}
    if not os.path.exists(filename):
        return ids
    with open(filename, "r", encoding="utf-8") as f:
        for line in f:
            if ',' in line:
                lang, interest_id = line.strip().split(",", 1)
                ids[lang.strip().lower()] = interest_id.strip()
    return ids

def get_system_lang():
    lang = locale.getdefaultlocale()[0]
    return lang.lower().replace('_', '-') if lang else "en-us"

def get_interest_id_and_lang(user_lang=None):
    ids = load_interest_ids()
    lang = user_lang.lower() if user_lang else get_system_lang()
    if lang in ids:
        return lang, ids[lang]
    base = lang.split("-")[0]
    for k in ids:
        if k.startswith(base):
            return k, ids[k]
    return "en-us", ids.get("en-us", next(iter(ids.values()), ""))

def iso_to_filetime(iso_str):
    try:
        dt = datetime.strptime(iso_str, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        return int((dt - datetime(1601, 1, 1, tzinfo=timezone.utc)).total_seconds() * 10**7)
    except Exception:
        return 130000000000000000

@app.route("/cg/v7/<lang>/news/Today.js")
def news_today(lang):
    lang_code, interest_id = get_interest_id_and_lang(lang)
    if not interest_id:
        return jsonify({"error": "No interest ID"}), 404

    url = (
        f"https://assets.msn.com/service/news/feed/pages/channelfeed?"
        f"InterestIds={interest_id}&activityId=EAEF7148-7FB2-4BF9-9B17-5BDE633C2FB0"
        f"&apikey=0QfOX3Vn51YCzitbLaRkTTBadtWpgTN8NZLW0C1SEM"
        f"&cm={lang_code}&it=web&memory=8&ocid=social-peregrine&scn=ANON&timeOut=2000"
        f"&user=m-31438E9A21C9613A37BC9B2C209E6070"
    )

    try:
        r = requests.get(url, timeout=5, verify=False)
        cards = r.json().get("sections", [{}])[0].get("cards", [])

        if not cards:
            return jsonify({"error": "No cards found"}), 404

        top = cards[0]
        img = top.get("images", [{}])[0]
        provider = top.get("provider", {})

        filetime = iso_to_filetime(top.get("publishedDateTime", "2025-01-01T00:00:00Z"))

        json_data = {
            "clusters": [
                {
                    "hero": {
                        "isFREOffline": 1,
                        "FREOfflineTitleResourceKey": "WelcomeToBingNews",
                        "FREOfflineSubtitleResourceKey": "PleaseConnectToInternet",
                        "content": {
                            "abstract": top.get("abstract", ""),
                            "headline": top.get("title", ""),
                            "byline": "",
                            "publicationDate": {
                                "published": {
                                    "utctime": filetime
                                }
                            },
                            "source": {
                                "favicon": provider.get("largeFaviconUrl", ""),
                                "name": provider.get("name", "")
                            }
                        },
                        "destination": "//application/view?entitytype=article&contentId=8694c80c-d657-4675-9ebd-8310f44023e8",
                        "heroImage": {
                            "anchorPoint": "Right",
                            "headerFont": "Light",
                            "image": {
                                "altText": img.get("caption", ""),
                                "attribution": f"{img.get('title', '')}/{provider.get('name', '')}",
                                "images": [
                                    {
                                        "height": 768,
                                        "name": "original",
                                        "url": img.get("url", ""),
                                        "width": 1190
                                    },
                                    {
                                        "height": 150,
                                        "name": "semanticZoom",
                                        "url": img.get("url", ""),
                                        "width": 310
                                    },
                                    {
                                        "height": 154,
                                        "name": "lowRes",
                                        "url": img.get("url", ""),
                                        "width": 238
                                    }
                                ]
                            }
                        }
                    },
                    "lastModified": {
                        "utctime": filetime
                    },
                    "type": "Hero"
                }
            ]
        }

        return jsonify(json_data)

    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route('/appex/PhoneTile/TileData', methods=['GET'])
def tile_data():
    lat = request.args.get('latitude')
    lon = request.args.get('longitude')
    unit = request.args.get('tempUnit', 'metric')
    lang = request.args.get('language', 'pt-BR')

    if not lat or not lon:
        return Response("Missing latitude or longitude", status=400)

    try:
        api_url = "https://assets.msn.com/service/weather/overview"
        params = {
            "apiKey": "j5i4gDqHL6nGYwx5wi5kRhXjtf2c5qgFX9fzfk0TOo",
            "lat": lat,
            "lon": lon,
            "units": unit,
            "locale": lang,
            "ocid": "",
            "user": "m-31438E9A21C9613A37BC9B2C209E6070",
            "includeWeatherTrends": "true",
            "includeCalendar": "false",
            "days": 5,
            "weatherTrendsScenarios": "TemperatureTrend,OverviewSummary,Summary,ClimateSummary",
        }

        response = requests.get(api_url, params=params, timeout=10, verify=False)
        data = response.json()

        weather_data = data.get("value", [{}])[0].get("responses", [{}])[0].get("weather", [{}])[0]
        current = weather_data.get("current", {})
        forecast_days = weather_data.get("forecast", {}).get("days", [])

        icon_code = str(current.get("icon", "na"))
        mapped_icon = icon_map.get(icon_code, "na")

        xml_parts = []
        xml_parts.append("<tile>")
        xml_parts.append(f"<unit>{unit}</unit>")

        # Current conditions
        xml_parts.append("<cc>")
        xml_parts.append(f"<temp>{round(current.get('temp', 0))}</temp>")
        xml_parts.append(f"<loc>{weather_data.get('location', {}).get('name', 'Unknown')}</loc>")
        xml_parts.append(f"<cap>{current.get('cap', '')}</cap>")
        xml_parts.append(f"<ws>{round(current.get('windSpd', 0))}</ws>")
        xml_parts.append(f"<wd>{current.get('windDir', '')}</wd>")
        xml_parts.append("<pop>100</pop>")
        xml_parts.append(f"<ic>{mapped_icon}</ic>")
        xml_parts.append("</cc>")

        # Forecast
        for idx, day in enumerate(forecast_days[:5], start=1):
            daily_day = day.get("daily", {}).get("day", {})
            daily_night = day.get("daily", {}).get("night", {})

            cap = daily_day.get("cap", "")
            hi = round(daily_day.get("temp", 0))
            lo = round(daily_night.get("temp", 0))
            icon = icon_map.get(str(daily_day.get("icon", "na")), "na")
            valid_str = daily_day.get("valid", datetime.utcnow().isoformat())
            valid_time = datetime.fromisoformat(valid_str)
            filetime = int((valid_time - datetime(1601, 1, 1)).total_seconds() * 10**7)

            xml_parts.append(f"<fc id=\"{idx}\">")
            xml_parts.append(f"<cap>{cap}</cap>")
            xml_parts.append(f"<hi>{hi}</hi>")
            xml_parts.append(f"<lo>{lo}</lo>")
            xml_parts.append(f"<ic>{icon}</ic>")
            xml_parts.append(f"<date>{filetime}</date>")
            xml_parts.append("</fc>")

        # Image routes
        base_url = "http://127.0.0.1/img/phone/default/tile"
        xml_parts.append(f"<img id=\"1\" url=\"{base_url}/small/{mapped_icon}.jpg\"/>")
        xml_parts.append(f"<img id=\"2\" url=\"{base_url}/wide/{mapped_icon}.jpg\"/>")
        xml_parts.append(f"<img id=\"3\" url=\"{base_url}/medium/{mapped_icon}.jpg\"/>")
        xml_parts.append(f"<img id=\"4\" url=\"{base_url}/lock/{mapped_icon}.jpg\"/>")

        xml_parts.append("<ac>0</ac>")
        xml_parts.append("<at/>")
        xml_parts.append("</tile>")

        return Response("\n".join(xml_parts), mimetype='application/xml')

    except Exception as e:
        return Response(f"Error: {str(e)}", status=500)

@app.route('/img/phone/default/tile/<size>/<icon>.jpg')
def serve_phone_tile(size, icon):
    # Sanitize input
    valid_sizes = ['small', 'wide', 'medium', 'lock']
    if size not in valid_sizes:
        abort(404)

    image_dir = os.path.join('static', 'img', 'phone', 'default', 'tile', size)
    filename = f"{icon}.jpg"

    # Fallback to 'na.jpg' if the requested icon doesn't exist
    if not os.path.exists(os.path.join(image_dir, filename)):
        filename = "na.jpg"

    return send_from_directory(image_dir, filename)



if __name__ == "__main__":
    app.run(host="0.0.0.0", port=80, debug=True)
