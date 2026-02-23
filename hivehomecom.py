import re
import json
from copy import deepcopy
import scrapy
from scrapy import Selector
from manual_scraper_ext.items import Manual


class HivehomeSpider(scrapy.Spider):
    name = "hivehome.com"
    start_urls = ["https://www.hivehome.com/guides"]
    custom_settings = {
        "DOWNLOAD_DELAY": 0.3,
        "CONCURRENT_REQUESTS": 5,
    }

    def parse(self, response, **kwargs):
        guide_tiles = response.css("a.ArticleItem_item__G_Gdd.ArticleItem_interaction__HqL8D")

        for guide_tile in guide_tiles:
            link = guide_tile.css("::attr(href)").get()
            product = (
                guide_tile.css("h4.ArticleItem_title__3yR32::text").get().replace("Hive", "").strip()
            )
            yield scrapy.Request(
                url=response.urljoin(link),
                callback=self.parse_product,
                meta={"product": product},
            )

    def parse_product(self, response):
        if "installer-club" in response.url:
            return

        script_tags = response.css("script::text").getall()

        target_script = next((s for s in script_tags if "articleItemsCollection" in s), "")
        formatted_pdfs = []

        if target_script:
            match = re.search(r'push\(\s*(\[.*\])\s*\)', target_script)

            if match:
                raw_data = json.loads(match.group(1))
                payload_str = raw_data[1]
                clean_json_str = re.sub(r'^\d+:', '', payload_str)
                data = json.loads(clean_json_str)

                items = data[3].get('articleItemsCollection', {}).get('items', [])

                for entry in items:
                    article = entry.get('article', {})
                    product_title = article.get('title')
                    model_2 = article.get('content')

                    modal_html_list = article.get('modal', {}).get('content', [])
                    full_html = "".join(modal_html_list)
                    sel = Selector(text=full_html)

                    shop_link = None
                    for link in sel.css('a::attr(href)').getall():
                        if "/shop/" in link:
                            shop_link = response.urljoin(link)
                            break

                    for link_node in sel.css('a'):
                        url = link_node.css('::attr(href)').get()
                        label = link_node.css('::text').get() or ""

                        if url and ".pdf" in url.lower():
                            full_pdf_url = response.urljoin(url)
                            pdf_entry = {
                                product_title: f"{label.strip()} : {full_pdf_url} : {shop_link} : {model_2}"
                            }
                            formatted_pdfs.append(pdf_entry)

        allowed_guides = ["User Guide", "Installation Guide"]
        formatted_pdfs = [
            entry for entry in formatted_pdfs 
            if any(any(guide in str(value) for guide in allowed_guides) for value in entry.values())
        ]

        product_div = response.css(".ArticleItem_item__G_Gdd.ArticleItem_interaction__HqL8D")
        for product in product_div:

            thumb = product.css("img::attr(src)").get()
            model = product.css("h4::text").get()

            matching_pdfs = []
            for entry in formatted_pdfs:
                for key, value in entry.items():
                    if model and key and model.strip() == key.strip():
                        matching_pdfs.append(value)
            
            default_url = response.url
            
            for pdf_value in matching_pdfs:
                parts = pdf_value.split(" : ", 3)
                if len(parts) >= 3:
                    pdf_url = parts[1].strip()
                    url = parts[2].strip() if len(parts) >= 3 and parts[2].strip() != "None" else None
                    label = parts[0].strip()
                    model_2 = parts[3].strip() if len(parts) >= 4 else None
                else:
                    pdf_url = pdf_value.strip()
                    url = None
                    label = ""
                    model_2 = ""
                
                if not url:
                    url = default_url
                
                if "User Guide" in label:
                    guide_type = "User Guide"
                elif "Installation Guide" in label:
                    guide_type = "Installation Guide"
                else:
                    guide_type = "User Guide"  # Default

                # Remove type from Model (https://www.hivehome.com/guides/ev-charging)
                if model and guide_type:
                    if guide_type.lower() in model.lower():
                        model = re.sub(guide_type, "", model, flags=re.IGNORECASE).strip()
                    if "hive" in model.lower():
                        model = re.sub("hive", "", model, flags=re.IGNORECASE).strip()

                if model_2:
                    model_2 = model_2.replace("Model:", "").strip()
                    model_2 = re.sub(r'\([^)]*\)', '', model_2).strip()
                    model_2 = re.sub(r' {2,}', ' ', model_2).strip()
                    model_2 = model_2.replace(" and ", "/").strip()
                    model_2 = model_2.replace(" & ", "/").strip()
                    model_2 = model_2.replace(" / ", "/").strip()

                    if model_2 and model and model_2.lower() in model.lower():
                        model_without_model_2 = re.sub(model_2, "", model, flags=re.IGNORECASE).strip()
                        if model_without_model_2:
                            model_2 = model_without_model_2 + " " + model_2
                    elif model_2 and model:
                        model_2 =  model + " " + model_2

                    if "/" in model_2:
                        parts = model_2.split()
                        slash_model_2 = next((part for part in parts if "/" in part), model_2)
                        split_models_2 = slash_model_2.split("/")
                        for split_model_2 in split_models_2:
                            if split_model_2.lower() in pdf_url.lower():
                                model_2 = model_2.replace(slash_model_2, split_model_2)
                                break
                else:
                    self.logger.warning(f"No model_2 found for {response.url}")

                if "(" in model and ")" in model:
                    match = re.search(r'\(([^)]+)\)', model)
                    if match:
                        text_in_parentheses = f"({match.group(1)})"
                        text_without_parentheses = match.group(1)
                        model = re.sub(r'\([^)]+\)', '', model).strip()
                        if text_in_parentheses not in model_2:
                            self.logger.info(f"model_2 is extracts form model {response.url}")
                            model_2 = model_2 + " " + text_without_parentheses if model_2 else text_without_parentheses

                manual = Manual()
                manual["brand"] = "HIVE"
                manual["product"] = response.meta["product"]
                manual["product_lang"] = "en"
                manual["file_urls"] = pdf_url
                manual["type"] = guide_type
                manual["url"] = url
                manual["thumb_urls"] = thumb
                manual["source"] = "https://hivehome.com/"

                split_model = model.split()
                slash_models = next((part for part in split_model if "/" in part), None)
                processed = False
                if slash_models:
                    models = slash_models.split("/")
                    for slash_model in models:
                        if any(c.isdigit() for c in slash_model) and slash_models in model:
                            c_model = model.replace(slash_models, slash_model)
                            c_model_2 = model_2
                            if slash_models in model_2:
                               c_model_2 = model_2.replace(slash_models, slash_model)
                            c_manual = deepcopy(manual)
                            # Special Case
                            if "plug" in model.lower() and not "active" in model.lower():
                                model = model.replace("Plug", "Active Plug")
                            if "plug" in model_2.lower() and not "active" in model_2.lower():
                                model_2 = model_2.replace("Plug", "Active Plug")

                            c_manual["model"] = c_model
                            mods_2 = clean_model_2(c_model_2)
                            for mod_2 in mods_2:
                                c_c_manual = deepcopy(c_manual)
                                c_c_manual["model_2"] = mod_2
                                yield c_c_manual

                            processed = True
                        elif not slash_model.isalnum():
                            break
                
                if not processed:
                    # Special Case
                    if "plug" in model.lower() and not "active" in model.lower():
                        model = model.replace("Plug", "Active Plug")
                    if "plug" in model_2.lower() and not "active" in model_2.lower():
                        model_2 = model_2.replace("Plug", "Active Plug")

                    manual["model"] = model
                    mods_2 = clean_model_2(model_2)
                    for mod_2 in mods_2:
                        c_manual = deepcopy(manual)
                        c_manual["model_2"] = mod_2
                        yield c_manual

def clean_model_2(model_2):
    if not model_2:
        return [model_2]
    
    if "/" in model_2:
        parts = model_2.split()
        slash_part = next((part for part in parts if "/" in part), None)
        
        if slash_part:
            split_models = slash_part.split("/")
            variants = []
            for split_model in split_models:
                variant = model_2.replace(slash_part, split_model)
                variants.append(variant)
            return variants
    
    return [model_2]