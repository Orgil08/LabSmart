# LabSmart өндөр түвшний шинэчлэлийн тэмдэглэл

Энэ шинэчлэл нь өмнөх `Lab_System_Oct12` project-ийг тусад нь шинэ website болголгүйгээр existing code/data/functionality дээр үргэлжлүүлсэн.

## Удирдамжаас баримталсан үндсэн зүйл
- Төхөөрөмжийн бүртгэл, QR олголт/буцаалт, эрхийн удирдлага, ашиглалтын шинжилгээ, ирээдүйн хэрэгцээ, зөвлөмж, тайлан, audit, засварын урсгалыг нэг системд холбосон.
- Prediction-ийг `session × төхөөрөмжийн төрөл` түвшинд авч, `requested_qty`-г эрэлтийн target гэж авч үзсэн.
- Олгосон тоог эрэлттэй шууд адилтгахгүй, нөөцөөс шалтгаалсан unmet demand-ийг тусад нь авч үзсэн.
- Cutoff-оос өмнөх мэдээлэл болон chronological evaluation зарчмыг хадгалсан.
- Rule baseline, Linear Regression, Random Forest, MAE/RMSE/Bias, fallback болон shortage recommendation-ийг нэг pipeline-д холбосон.
- Бодит өгөгдөлгүй үед synthetic demo өгөгдлийг зөвхөн pipeline/UI test гэж тэмдэглэсэн.

## Existing functionality preservation
Хуучин `equipment`, `users`, `audit`, `loans` өгөгдөл хадгалагдана. Existing search/filter, equipment CRUD, loan/return, login/register, routes, UI pages-ийг устгаагүй. Шинэ migration-ууд нэмэлт байдлаар хийгдсэн.

## Нэмэгдсэн бизнес урсгал
- Student request гаргана.
- Staff/Admin хүсэлтийг батлах эсвэл татгалзах боломжтой.
- Батлагдсан хүсэлтийг QR/asset checkout-той холбож болно.
- Borrowed asset нь request-ийн `issued_qty`-ийг шинэчилнэ.
- Return хийсний дараа төлөв болон түүх шинэчлэгдэнэ.

## ML шинэчлэл
`app/ml_pipeline.py` нь:
1. Түүхэн demand feature үүсгэнэ.
2. Chronological train/test салгалт хийнэ.
3. Rule baseline болон хоёр ML model-ийг шалгана.
4. Validation дээр model сонгоно.
5. Сонгосон model болон бусад benchmark-ийг эцсийн test дээр тайлагнана.
6. Ирээдүйн session × төхөөрөмжийн төрлөөр prediction үүсгэнэ.
7. Raw prediction-ийг хадгалж, шийдвэрт ашиглах тоог дээш бүхэлчилнэ.
8. Prediction → available interval → shortage → recommendation урсгалыг үүсгэнэ.
9. ML ажиллахгүй/өгөгдөл хүрэлцэхгүй үед rule fallback ашиглана.

Synthetic history нь бодит нарийвчлалын нотолгоо биш.

## UI/UX
- Landing → Login/Register → role-based app урсгал
- Монгол хэл дээр энгийн copy
- Technical мэдээлэл “Нэмэлт мэдээлэл” хэсэгт
- Request approval dialog, maintenance completion dialog
- Dashboard alert + quick actions
- Notification center
- Settings
- Loading / empty / error / success state
- Mobile drawer, responsive table/card layout
- Visible keyboard focus, ARIA, reduced-motion support

## Security / reliability
- HttpOnly + SameSite session cookie
- CSRF token
- PBKDF2-HMAC-SHA256 password hashing
- Login rate limit
- Server-side capability checks
- Input validation
- Security response headers
- Transactional loan state change
- Audit trail
- Migration preserves existing data

## Шалгалт
- **28/28 integration tests PASS** (scikit-learn-тэй болон сангүй хоёр горимд)
- Python `py_compile` PASS
- JavaScript `node --check` PASS
- HTML ID uniqueness/selector reference check PASS
- Final project нь existing SQLite demo data-тай хамт шинэ batch model run болон prediction metadata агуулна.

## Код сайжруулалт ба алдааны засвар (2026-12)

### Аюулгүй байдал
- Оюутан `/api/loans` дээр нэр нь ижил (латин) өөр хэрэглэгчийн олголтыг харах боломжтой байсныг зассан — одоо зөвхөн `issued_by`-аар шүүнэ.
- `/api/equipment/{id}/history` болон `/api/audit/{id}` нь `audit` эрх шаарддаг болсон (өмнө нь оюутан ч уншиж болдог байсан).
- Нууц үг сэргээх хүсэлтэд rate limit нэмсэн (1 минутад 5).
- Байхгүй хэрэглэгчээр нэвтрэх оролдлого ч гэсэн PBKDF2 тооцоолдог болсон (timing-оор бүртгэл таах боломжгүй).
- ML алдааны дотоод мэдээллийг хэрэглэгчид буцаахаа больж, серверийн log-д бичдэг болсон.

### Найдвартай ажиллагаа
- `with sqlite3.connect()` нь холболтыг хаадаггүй тул хүсэлт бүрт file handle алдагдаж байсныг `ClosingConnection`-оор зассан.
- SQLite WAL горим асаасан (уншилт/бичилт зэрэг явагдана).
- Хугацаа нь дууссан session болон rate-limit бичлэгийг цэвэрлэдэг болсон; дундын state-ийг lock-оор хамгаалсан.
- Нэг зэрэг хоёр ML batch ажиллахаас сэргийлсэн (409).
- `Ctrl+C`-ээр сервер цэвэрхэн зогсдог; `--host`/`LAB_HOST` тохиргоо нэмсэн (Docker дотор `127.0.0.1`-д bind хийснээс болж сервер хүрэгдэхгүй байсан).

### Бизнес логик
- ML batch-ийг давтан ажиллуулах бүрт таамаг, зөвлөмж, мэдэгдэл давхардаж байсныг зассан — API нь (session, төрөл) бүрийн хамгийн сүүлийн таамгийг л харуулна.
- `scikit-learn` байхгүй үед `model_runs` хоосон үлдэж байсныг зассан — дүрмийн baseline-ийг ижил хугацааны test дээр үнэлж хадгална.
- Хүсэлт батлах үйлдлийг atomic болгосон (хоёр хүн зэрэг шийдвэрлэхэд 409), `approved_qty` хамгийн багадаа 1, `unmet_qty`-г батлах үед тооцно.
- Хүсэлтийн мэдэгдэл QR олголт бүрийн дараа дахин үүсдэг байсныг зассан.
- Засварын ажлыг давхар дуусгах, олгогдсон төхөөрөмжийг засварт оруулах, олголттой төхөөрөмжийг гараар `available` болгох, олголтгүйгээр `in_use` болгохыг хориглосон.
- Засварын огноог ISO форматаар шалгадаг болсон.

### UI
- Content-Security-Policy нь `style="..."` атрибутыг хаадаг тул dashboard-ын ашиглалтын график болон төлөвийн donut бодит өгөгдлөөр зурагддаггүй байсныг зассан (CSSOM ашиглана). Donut-ийн өнгө `var()`-гүй бичигдсэн алдааг мөн зассан.
