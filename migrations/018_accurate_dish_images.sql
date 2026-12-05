-- Migration 018: Assign dedicated, dish-accurate local photographs to all 50 seeded dishes.

UPDATE food_items SET image_url = '/static/images/dishes/tra-dao-cam-sa.jpg'        WHERE name = 'Trà đào cam sả';
UPDATE food_items SET image_url = '/static/images/dishes/com-ba-roi-kho-tieu.jpg'   WHERE name = 'Cơm ba rọi kho tiêu tộ';
UPDATE food_items SET image_url = '/static/images/dishes/com-ca-hu-kho-to.jpg'      WHERE name = 'Cơm cá hú kho tộ';
UPDATE food_items SET image_url = '/static/images/dishes/com-ga-xe-phay.jpg'        WHERE name = 'Cơm gà xé phay lá chanh';
UPDATE food_items SET image_url = '/static/images/dishes/com-muc-xao-sa-te.jpg'     WHERE name = 'Cơm mực xào sa tế';
UPDATE food_items SET image_url = '/static/images/dishes/com-bo-xao-thien-ly.jpg'   WHERE name = 'Cơm bò xào bông thiên lý';
UPDATE food_items SET image_url = '/static/images/dishes/canh-kho-qua.jpg'          WHERE name = 'Canh khổ qua nhồi thịt';
UPDATE food_items SET image_url = '/static/images/dishes/tra-chanh-mat-ong.jpg'     WHERE name = 'Trà chanh mật ong sả';

UPDATE food_items SET image_url = '/static/images/dishes/salad-bo-nuong.jpg'        WHERE name = 'Salad bò nướng tiêu đen';
UPDATE food_items SET image_url = '/static/images/dishes/bowl-tom-su.jpg'           WHERE name = 'Bowl tôm sú nướng chanh dây';
UPDATE food_items SET image_url = '/static/images/dishes/salad-ca-ngu.jpg'          WHERE name = 'Salad cá ngừ đại dương sốt chanh';
UPDATE food_items SET image_url = '/static/images/dishes/com-gao-lut-teriyaki.jpg'  WHERE name = 'Cơm gạo lứt ức gà sốt Teriyaki';
UPDATE food_items SET image_url = '/static/images/dishes/banh-mi-bo-trung.jpg'      WHERE name = 'Bánh mì nguyên cám kẹp bơ trứng';
UPDATE food_items SET image_url = '/static/images/dishes/soup-bi-do.jpg'            WHERE name = 'Soup bí đỏ kem hạt điều';
UPDATE food_items SET image_url = '/static/images/dishes/wrap-ga-nuong.jpg'         WHERE name = 'Wrap gà nướng rau củ nguyên cám';
UPDATE food_items SET image_url = '/static/images/dishes/nuoc-ep-dua-cam.jpg'       WHERE name = 'Nước ép dứa cam cà rốt';
UPDATE food_items SET image_url = '/static/images/dishes/sinh-to-bo-chuoi.jpg'      WHERE name = 'Sinh tố bơ chuối yến mạch';
UPDATE food_items SET image_url = '/static/images/dishes/sinh-to-viet-quat.jpg'     WHERE name = 'Sinh tố việt quất sữa chua';
UPDATE food_items SET image_url = '/static/images/dishes/tra-matcha-yen-mach.jpg'   WHERE name = 'Trà Matcha yến mạch ít ngọt';
UPDATE food_items SET image_url = '/static/images/dishes/nuoc-ep-dua-hau.jpg'       WHERE name = 'Nước ép dưa hấu bạc hà';

UPDATE food_items SET image_url = '/static/images/dishes/bun-bo-tai-nam.jpg'        WHERE name = 'Bún bò tái nạm gân';
UPDATE food_items SET image_url = '/static/images/dishes/bun-bo-gio-heo.jpg'        WHERE name = 'Bún bò giò heo chả cua';
UPDATE food_items SET image_url = '/static/images/dishes/bun-bo-bap-hoa.jpg'        WHERE name = 'Bún bò bắp hoa';
UPDATE food_items SET image_url = '/static/images/dishes/bun-thit-nuong.jpg'        WHERE name = 'Bún thịt nướng mắm nêm';
UPDATE food_items SET image_url = '/static/images/dishes/mi-quang-ga.jpg'           WHERE name = 'Mì Quảng gà ta trứng cút';
UPDATE food_items SET image_url = '/static/images/dishes/com-hen-hue.jpg'           WHERE name = 'Cơm hến Vỹ Dạ';
UPDATE food_items SET image_url = '/static/images/dishes/bun-hen-hue.jpg'           WHERE name = 'Bún hến đặc sản Huế';
UPDATE food_items SET image_url = '/static/images/dishes/banh-bot-loc.jpg'          WHERE name = 'Bánh bột lọc lá chuối (5 cái)';
UPDATE food_items SET image_url = '/static/images/dishes/banh-nam-hue.jpg'          WHERE name = 'Bánh nậm Huế (5 cái)';
UPDATE food_items SET image_url = '/static/images/dishes/cha-gio-tom-thit.jpg'      WHERE name = 'Chả giò tôm thịt giòn rụm';
UPDATE food_items SET image_url = '/static/images/dishes/che-buoi.jpg'              WHERE name = 'Chè bưởi cố đô';
UPDATE food_items SET image_url = '/static/images/dishes/che-bot-loc-heo-quay.jpg'  WHERE name = 'Chè bột lọc heo quay';
UPDATE food_items SET image_url = '/static/images/dishes/tra-tac-xi-muoi.jpg'       WHERE name = 'Trà tắc xí muội';

UPDATE restaurants
SET avatar_url = COALESCE(avatar_url, '/static/images/bun-bo-avatar.jpg'),
    banner_url = COALESCE(banner_url, '/static/images/bep-nha-banner.jpg')
WHERE slug = 'pho-xua-gia-truyen-ha-noi';
