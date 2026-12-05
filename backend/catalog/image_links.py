from catalog.crop import crop_query


def public_image_link(rel: str, public_base_url: str, crop: tuple[float, float, float] | None) -> str:
    rel_clean = rel.lstrip("/")
    base = f"{public_base_url.rstrip('/')}/api/img/{rel_clean}"
    return f"{base}?w=1200{crop_query(crop)}"
