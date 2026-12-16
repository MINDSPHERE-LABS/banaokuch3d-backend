import asyncio
import datetime
from app.database import connect_to_mongo
from app import crud

async def main():
    await connect_to_mongo()
    prods = await crud.get_all_products_for_sitemap()
    today_str = datetime.datetime.utcnow().strftime("%Y-%m-%d")
    
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
        '  <!-- Core Landing Pages -->',
        '  <url>',
        '    <loc>https://www.banaokuch3d.com/</loc>',
        f'    <lastmod>{today_str}</lastmod>',
        '    <changefreq>daily</changefreq>',
        '    <priority>1.0</priority>',
        '  </url>',
        '  <url>',
        '    <loc>https://www.banaokuch3d.com/?page=catalog</loc>',
        f'    <lastmod>{today_str}</lastmod>',
        '    <changefreq>daily</changefreq>',
        '    <priority>0.9</priority>',
        '  </url>',
        '  <url>',
        '    <loc>https://www.banaokuch3d.com/?page=about</loc>',
        '    <changefreq>monthly</changefreq>',
        '    <priority>0.5</priority>',
        '  </url>',
        '  <url>',
        '    <loc>https://www.banaokuch3d.com/?page=shipping</loc>',
        '    <changefreq>monthly</changefreq>',
        '    <priority>0.5</priority>',
        '  </url>',
        '  <url>',
        '    <loc>https://www.banaokuch3d.com/?page=terms</loc>',
        '    <changefreq>monthly</changefreq>',
        '    <priority>0.4</priority>',
        '  </url>',
        '  <url>',
        '    <loc>https://www.banaokuch3d.com/?page=refund</loc>',
        '    <changefreq>monthly</changefreq>',
        '    <priority>0.4</priority>',
        '  </url>',
        '  <url>',
        '    <loc>https://www.banaokuch3d.com/?page=privacy</loc>',
        '    <changefreq>monthly</changefreq>',
        '    <priority>0.4</priority>',
        '  </url>',
        '  <!-- Products -->',
    ]

    for p in prods:
        slug = p['slug']
        lastmod = p.get('lastmod') or today_str
        lines.extend([
            '  <url>',
            f'    <loc>https://www.banaokuch3d.com/product/{slug}</loc>',
            f'    <lastmod>{lastmod}</lastmod>',
            '    <changefreq>weekly</changefreq>',
            '    <priority>0.8</priority>',
            '  </url>'
        ])

    lines.append('</urlset>')
    xml_content = "\n".join(lines) + "\n"
    
    target_path = r"c:\Users\Vaibhav\Desktop\BANAOKUCH3D\banaokuch3d-frontend\public\sitemap.xml"
    with open(target_path, "w", encoding="utf-8") as f:
        f.write(xml_content)
    print(f"Successfully generated sitemap with {len(prods)} products at {target_path}")

if __name__ == "__main__":
    asyncio.run(main())

