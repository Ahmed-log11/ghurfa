# دليل تجميع كتالوج المنتجات

**المطلوب من كل واحد:** 60 منتج حقيقي من متجر سعودي واحد. لكل منتج: صف في الجدول المشترك، وصورة أو أكثر في مجلد الصور المشترك.

**المقاسات أهم شي في المشروع كله.** منتج مقاسه غلط أسوأ من منتج ناقص.

| وين | الرابط |
| --- | --- |
| الجدول (البيانات) | [Ghurfa — Product catalog](https://docs.google.com/spreadsheets/d/1lkWSjqIrdBJctmqcX1E6a3hckWSOFJelCFSQCNiztwI/edit) |
| مجلد الصور | [Ghurfa — Product images](https://drive.google.com/drive/folders/1hqqlG6ON2rYPFda1BUChfEOM-KALwIvl) |

---

## 1. مين يجمع من وين

| الشخص | المتجر | أرقام منتجاته |
| --- | --- | --- |
| أحمد | بان هوم أو هومز آر أص | `p_1001` إلى `p_1060` |
| الشخص 2 | ايكيا السعودية (ikea.com/sa) | `p_2001` إلى `p_2060` |
| شادن | أبيات (abyat.com) | `p_3001` إلى `p_3060` |
| الشخص 4 | هوم سنتر | `p_4001` إلى `p_4060` |

قبل ما تبدأ، تأكد إن موقع متجرك يعرض المقاسات لكل منتج. لو ما يعرضها، اختر متجر ثاني وبلّغ الفريق.

### كم منتج من كل فئة

| الفئة (`category`) | وش تشمل | العدد |
| --- | --- | --- |
| `bed` | أسرّة | 6 |
| `wardrobe` | دواليب | 5 |
| `nightstand` | كومودينو | 5 |
| `sofa` | كنب وجلسات مجلس | 10 |
| `table` | طاولات قهوة وجانبية | 6 |
| `rug` | سجاد | 6 |
| `lighting` | أباجورات ولمبات أرضية ومعلقة | 6 |
| `decor` | لوحات ومرايا ومزهريات | 8 |
| `desk_chair` | كراسي مكتب | 5 |
| `desk` | مكاتب | 3 |
| `tv_unit` | طاولات تلفزيون (الطاولة بس، التلفزيون نفسه مو منتج) | 3 |
| `prayer_mat` | سجادات صلاة | 3 |
| **المجموع** | | **66** |

داخل كل فئة نوّع في الستايل والسعر (رخيص ومتوسط وغالي).

---

## 2. خطوات المنتج الواحد

كرر هذي الخطوات لكل منتج:

1. **افتح صفحة المنتج** في موقع المتجر.
2. **تأكد إن المقاسات موجودة.** لو ما فيه مقاسات، اترك المنتج وروح لغيره.
3. **أضف صف في تبويب Products** (الأعمدة في القسم 3).
4. **نزّل الصور** وسمّها وارفعها للمجلد (القسم 4).
5. **قارن الصف بصفحة المتجر مرة ثانية،** وبعدها علّم مربع `verified`.

---

## 3. أعمدة الجدول

كل صف = منتج واحد. ابدأ من الصف 3، لأن الصف 2 مثال.

| العمود | وش تكتب | مثال |
| --- | --- | --- |
| `product_id` | الرقم اللي بعده في نطاقك | `p_2001` |
| `name` | اسم المنتج زي ما هو في الموقع | `Bed frame 160x200` |
| `category` | من القائمة | `bed` |
| `store` | من القائمة | `IKEA` |
| `width_cm` | العرض بالسنتيمتر، رقم بس | `160` |
| `depth_cm` | العمق بالسنتيمتر (للسرير: الطول) | `209` |
| `height_cm` | الارتفاع بالسنتيمتر | `100` |
| `price_sar` | السعر بالريال، رقم بس | `1295` |
| `url` | رابط صفحة المنتج | `https://www.ikea.com/sa/...` |
| `image_file` | اسم الصورة الرئيسية | `p_2001.jpg` |
| `style_tags` | ستايل أو اثنين، بينهم `;` | `minimal;scandinavian` |
| `added_by` | اسمك، من القائمة | `Ahmed` |
| `verified` | علّمه بعد ما تراجع الصف | ✓ |
| `notes` | أي ملاحظة (اختياري) | `المقاس من الكتالوج PDF` |
| `room_type` | يناسب أي غرفة: `bedroom` أو `majlis` أو `both` | `bedroom` |
| `seats` | عدد المقاعد، للكنب وجلسات المجلس بس (غيرها اتركه فاضي) | `3` |
| `image_url` | رابط الصورة الرئيسية في موقع المتجر | `https://www.ikea.com/sa/...jpg` |

**وسوم الستايل المسموحة (فقط هذي):**
`modern_najdi` · `minimal` · `classic_gulf` · `japandi` · `contemporary` · `warm_modern` · `scandinavian`

### قواعد البيانات
1. **المقاسات من صفحة المتجر فقط.** لا تخمّنها من الصورة.
2. **مقاس المنتج نفسه، مو مقاس الكرتون.** بعض المواقع تعرض مقاس التغليف.
3. **الترتيب دائمًا: عرض، عمق، ارتفاع.** لو الموقع بالإنش، اضرب في 2.54.
4. **السعر الأصلي** مو سعر الخصم المؤقت.
5. **ولا خانة فاضية** إلا `notes`، و `seats` لغير الكنب.
6. **ولا منتج مكرر.**

---

## 4. الصور

### ليش نحفظها وما نكتفي بالرابط؟
- تحويل الـ 3D (TRELLIS.2) يحتاج ملف صورة.
- مطابقة الذوق (CLIP) تحلل الصورة نفسها.
- الروابط تتغير أو تنحذف، ولو صار هذا يوم العرض يخرب الديمو.

### أي صورة تختار
| ✅ اختر | ❌ تجنّب |
| --- | --- |
| المنتج لحاله على خلفية بيضاء أو سادة | صورة المنتج داخل غرفة مع أثاث ثاني |
| المنتج كامل وواضح | صورة مقصوصة أو قريبة على جزء |
| 512 بكسل أو أكبر | صورة مصغّرة (thumbnail) |
| الصورة الأصلية | صورة عليها نص أو شعار أو علامة خصم |

**الصورة الرئيسية لازم تكون على خلفية سادة.** لو المتجر ما عنده صورة كذا للمنتج، اختر منتج ثاني.

### كم صورة
- **صورة رئيسية واحدة (إجباري):** الواجهة الأمامية أو زاوية مائلة شوي.
- **زوايا إضافية (اختياري، بس تفرق في جودة الـ 3D):** جانب، خلف، فوق. حد أقصى 4 صور للمنتج.

### طريقة التنزيل
1. في صفحة المنتج، اضغط على الصورة عشان تفتح بحجمها الكامل.
2. كليك يمين ← **Save image as** (حفظ الصورة باسم).
3. لو انحفظت بصيغة `.webp` أو `.avif`، حوّلها لـ JPG (أي موقع تحويل أو Preview في الماك).
4. افتح الصورة وتأكد إن عرضها 512 بكسل أو أكثر.

### التسمية
الاسم = `product_id` + حرف الزاوية + `.jpg`. **حروف صغيرة، بدون مسافات.**

| الصورة | الاسم |
| --- | --- |
| الرئيسية | `p_2001.jpg` |
| زاوية ثانية | `p_2001_b.jpg` |
| زاوية ثالثة | `p_2001_c.jpg` |
| زاوية رابعة | `p_2001_d.jpg` |

في الجدول، عمود `image_file` فيه **اسم الصورة الرئيسية بس** (`p_2001.jpg`). الزوايا الإضافية نلقاها من الاسم.

### الرفع
- ارفع كل الصور **مباشرة في مجلد [Ghurfa — Product images](https://drive.google.com/drive/folders/1hqqlG6ON2rYPFda1BUChfEOM-KALwIvl)**، بدون مجلدات فرعية.
- قبل الرفع، تأكد إن كل صف في الجدول له صورة بنفس الاسم بالضبط.

---

## 5. لو بتجمع بسكريبت أو بمساعدة Claude

مسموح. المهم النتيجة. بس:
- شوف `robots.txt` وشروط الموقع قبل.
- خل السكريبت بطيء: طلب واحد كل 2 إلى 3 ثواني.
- **كل منتج يتجمع آليًا لازم تراجعه بنفسك** (الخطوة 5 فوق). الأدوات الآلية تخلط بين العرض والعمق، أو تاخذ مقاس الكرتون.

> في العرض نقول: جمعنا عينة للنموذج الأولي، وفي المنتج الحقيقي نتعاقد مع المتاجر على بيانات رسمية.

### لو بترسل هذا الملف لـ Claude
أرسل الملف كامل، وانسخ معه هذا الطلب (عدّل الأقواس):

```text
I am collecting furniture products for our team catalog. Follow the attached CATALOG.md exactly.

My details:
- Store: [store name and website]
- My ID range: [p_2001 to p_2060]
- added_by: [my name]

Output I need:
1. A CSV with exactly these 17 columns in this order:
   product_id,name,category,store,width_cm,depth_cm,height_cm,price_sar,url,image_file,style_tags,added_by,verified,notes,room_type,seats,image_url
2. For every product, the URL of the main image (plain background, at least 512 px), plus up to 3 extra angle URLs if they exist.
3. Image file names following: p_XXXX.jpg (main), p_XXXX_b.jpg, p_XXXX_c.jpg, p_XXXX_d.jpg (extra angles).

Rules:
- Dimensions in cm, order width, depth, height, taken from the store page only. Product size, not box size. If missing, skip the product.
- category must be one of: bed, wardrobe, nightstand, sofa, table, rug, lighting, decor, desk_chair, prayer_mat, desk, tv_unit
- style_tags: one or two of: modern_najdi, minimal, classic_gulf, japandi, contemporary, warm_modern, scandinavian, separated by ;
- Quota: bed 6, wardrobe 5, nightstand 5, sofa 10, table 6, rug 6, lighting 6, decor 8, desk_chair 5, prayer_mat 3, desk 3, tv_unit 3.
- price_sar is the regular price, number only.
- room_type: bedroom, majlis or both. seats: number of seats for sofa only, empty for everything else. image_url: URL of the main image.
- Leave verified as FALSE. I will check each row myself.
- If you are not sure about a value, leave the row out and tell me why instead of guessing.
```

بعدها راجع كل صف بنفسك، والصقه في الجدول، ونزّل الصور وارفعها بالأسماء الصحيحة.

---

## 6. الفحص قبل الاستخدام (مسؤولية الشخص 4)

سكريبت يفحص الكتالوج كامل:
- [ ] كل الأعمدة الـ 17 موجودة، وما فيه خانة فاضية إلا `notes` و `seats` لغير الكنب
- [ ] `product_id` ما يتكرر، وضمن نطاق صاحبه
- [ ] `category` و `style_tags` من القوائم المسموحة
- [ ] المقاسات منطقية حسب الفئة (الجدول تحت)
- [ ] الأسعار أرقام موجبة
- [ ] كل صف له صورة رئيسية في المجلد بنفس الاسم
- [ ] كل الصور 512 بكسل أو أكثر

في الآخر الجدول يتحول لـ `data/catalog/products.csv`، والصور تنتقل لـ `data/catalog/images/`.

### حدود منطقية للمقاسات (تقريبية)
| الفئة | العرض (سم) | العمق (سم) | الارتفاع (سم) |
| --- | --- | --- | --- |
| `bed` | 90 – 220 | 190 – 230 | 30 – 160 |
| `wardrobe` | 40 – 300 | 40 – 70 | 150 – 260 |
| `nightstand` | 30 – 70 | 30 – 60 | 35 – 80 |
| `sofa` | 60 – 400 | 60 – 120 | 30 – 110 |
| `table` | 30 – 160 | 30 – 100 | 25 – 80 |
| `rug` | 60 – 400 | 60 – 500 | 0 – 3 |
| `lighting` | 10 – 80 | 10 – 80 | 20 – 200 |
| `decor` | 5 – 200 | 1 – 60 | 5 – 200 |
| `desk_chair` | 40 – 80 | 40 – 90 | 70 – 130 |
| `desk` | 60 – 180 | 40 – 90 | 70 – 80 |
| `tv_unit` | 80 – 240 | 30 – 60 | 30 – 80 |
| `prayer_mat` | 60 – 90 | 100 – 130 | 0 – 3 |

أي منتج يفشل في الفحص يرجع لصاحبه يصححه.
