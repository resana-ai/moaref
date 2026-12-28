# معرف · امکانات

[معرفی](index.md) · **امکانات** · [دستیار و عامل‌ها](agents.md) · [رابط‌ها](interfaces.md) · [راه‌اندازی](deployment.md) · [English](../en/features.md)

برای یک موقعیت برنامهٔ معرفی باز کنید. شرایط و زمان استحقاق پاداش را بنویسید و دعوت‌نامهٔ همکار را پیش‌نمایش کنید. نخستین معرفی را تا بررسی و تصمیم پاداش دنبال کنید.

<p align="center"><img src="../figures/features.svg" alt="آغاز کار و راهنماها" width="496"></p>

| راهنما | پیش از شروع |
| --- | --- |
| [تعریف برنامهٔ معرفی](features.md#topic-program-rules) | مدیر منابع انسانی پس از تعیین سیاست معرفی نیرو به «برنامه‌ها» می‌رود. |
| [انتشار و پذیرش شرایط](features.md#topic-program-terms) | مدیر مجاز در «برنامه‌ها ← جزئیات برنامه ← شرایط» کار می‌کند. معرف از پرتال همکاران وارد می‌شود. |
| [افزودن موقعیت قابل معرفی](features.md#topic-referable-jobs) | کارشناس جذب پس از انتخاب برنامهٔ مربوط به «موقعیت‌ها» می‌رود. |
| [ساخت لینک معرفی شخصی](features.md#topic-share-link) | همکار واجد شرایط پس از پذیرش قوانین، یک موقعیت را در پرتال همکاران باز می‌کند. |
| [معرفی مستقیم](features.md#topic-direct-referral) | وقتی برنامه معرفی مستقیم را مجاز کرده، شرایط پذیرفته شده و سهمیهٔ روزانه باقی مانده است، همکار بخش «معرفی» را باز می‌کند. |
| [پیگیری پیشرفت استخدام](features.md#topic-referral-pipeline) | کارشناس جذب پس از دریافت معرفی، بخش «معرفی‌ها» یا برد آن را باز می‌کند. |
| [بررسی تعارض و معرفی تکراری](features.md#topic-review-queue) | بازبین مجاز منابع انسانی برای موارد تکراری، رابطهٔ طرفین یا تعارض منافع وارد «صف بررسی» می‌شود. |
| [بررسی استحقاق پاداش](features.md#topic-reward-triage) | منابع انسانی با رسیدن پایان دورهٔ آزمایشی از پیشخوان یا «پاداش‌ها ← مهلت‌ها» شروع می‌کند. |
| [تأیید پاداش](features.md#topic-reward-approval) | تأییدکنندهٔ مجاز در «پاداش‌ها» یک مورد واجد شرایط را باز می‌کند. |
| [خروجی و تطبیق حقوق](features.md#topic-payroll-batch) | مسئول حقوق با پاداش‌های تأییدشده و الگوی آماده در «تنظیمات ← حقوق» وارد بخش حقوق می‌شود. |
| [رسیدگی به اعتراض](features.md#topic-appeals) | همکار از «معرفی‌های من» یا «پاداش‌های من» شروع می‌کند و بازبین مجاز به «اعتراض‌ها» می‌رود. |

![معرف](../../images/workspace.png)

معرف برنامه، موقعیت و معرف را به هم وصل می‌کند. پیش از بررسی شرایط پاداش، مرحلهٔ معرفی را ببینید. ذخیرهٔ پیش‌نویس پیامی نمی‌فرستد.

<a id="topic-program-rules"></a>

## تعریف برنامهٔ معرفی

<p align="center"><img src="../figures/guide-program-rules.svg" alt="تعریف برنامهٔ معرفی" width="496"></p>

مدیر منابع انسانی پس از تعیین سیاست معرفی نیرو به «برنامه‌ها» می‌رود.

### مراحل انجام

1. نام برنامه و پاداش پایه را به تومان وارد کنید.
2. مدت اعتبار معرفی، شرط دورهٔ آزمایشی و موارد استثنا را مشخص کنید.
3. وضعیت پاداش پس از خروج معرف را بررسی کنید.

### نمونهٔ عملی

کارگاه برای معرفی، مهلت ۱۸۰روزه، دورهٔ آزمایشی ۶۰روزه و پاداش پایهٔ پنج میلیون تومان تعیین می‌کند. دو پرونده به‌جز تاریخ ثبت شرایط یکسانی دارند. یکی ۱۷۰ روز پیش ثبت شده و دیگری ۱۹۰ روز پیش.

فقط معرفی ۱۷۰ روز قبل در این بازه است. پیش از سررسید دانستن پاداش، شرط دورهٔ آزمایشی را جداگانه بررسی کنید.

### بررسی نتیجه

پیش از دعوت همکاران، شرایط را منتشر و برنامه را فعال کنید. قواعد اختصاصی هر موقعیت را جداگانه مرور کنید.

> **نکتهٔ کاربردی**
>
> یک معرفی را درست پیش از پایان دورهٔ انتساب و یکی را پس از آن بررسی کنید. اثر استخدام دیرتر بر پاداش را پیش از شروع برنامه روشن کنید.

### رابط‌ها و ابزارهای این کار

- [`POST /v1/programs`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=api&item=post+%2Fv1%2Fprograms)
- [`GET /v1/programs/{program_id}`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=api&item=get+%2Fv1%2Fprograms%2F%7Bprogram_id%7D)
- [`GET /v1/programs/{program_id}/reward-rules`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=api&item=get+%2Fv1%2Fprograms%2F%7Bprogram_id%7D%2Freward-rules)
- [`moaref.get_program`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=tools&item=read+moaref.get_program)
- [`moaref.list_reward_rules`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=tools&item=read+moaref.list_reward_rules)

[صفحهٔ تعاملی](../../explore.html?lang=fa#guide/program-rules) · [همهٔ قابلیت‌ها](features.md)

<a id="topic-program-terms"></a>

## انتشار و پذیرش شرایط

<p align="center"><img src="../figures/guide-program-terms.svg" alt="انتشار و پذیرش شرایط" width="496"></p>

مدیر مجاز در «برنامه‌ها ← جزئیات برنامه ← شرایط» کار می‌کند. معرف از پرتال همکاران وارد می‌شود.

### مراحل انجام

1. متن شرایط و خلاصهٔ تغییرات را بنویسید.
2. نیاز به پذیرش دوباره را مشخص و نسخه را منتشر کنید.
3. همکاران شرایط جاری را می‌خوانند و می‌پذیرند.

### نمونهٔ عملی

پس از تغییر مقررات، منابع انسانی نسخهٔ سوم شرایط برنامهٔ کارگاه را با الزام پذیرش دوباره منتشر می‌کند. سینا قبلاً نسخهٔ دوم را پذیرفته است.

سینا باید متن تازه و خلاصهٔ تغییراتش را ببیند. پیش از اشتراک شغل، ثبت پذیرش او برای نسخهٔ سوم را بررسی کنید.

### بررسی نتیجه

نسخهٔ منتشرشده در دسترس همکاران قرار می‌گیرد. اگر امکان اشتراک نیست، فعال بودن برنامه و پذیرش نسخهٔ فعلی را بررسی کنید.

> **نکتهٔ کاربردی**
>
> اگر مبلغ پاداش یا استثناها تغییر کرده، خلاصه را روشن بنویسید. ببینید عضو قبلی کدام نسخه را باید بپذیرد.

### رابط‌ها و ابزارهای این کار

- [`POST /v1/programs/{program_id}/terms`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=api&item=post+%2Fv1%2Fprograms%2F%7Bprogram_id%7D%2Fterms)
- [`POST /v1/me/terms/accept`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=api&item=post+%2Fv1%2Fme%2Fterms%2Faccept)
- [`GET /v1/programs/{program_id}/acceptances`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=api&item=get+%2Fv1%2Fprograms%2F%7Bprogram_id%7D%2Facceptances)
- [`moaref.get_program_terms`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=tools&item=read+moaref.get_program_terms)

[صفحهٔ تعاملی](../../explore.html?lang=fa#guide/program-terms) · [همهٔ قابلیت‌ها](features.md)

<a id="topic-referable-jobs"></a>

## افزودن موقعیت قابل معرفی

<p align="center"><img src="../figures/guide-referable-jobs.svg" alt="افزودن موقعیت قابل معرفی" width="496"></p>

کارشناس جذب پس از انتخاب برنامهٔ مربوط به «موقعیت‌ها» می‌رود.

### مراحل انجام

1. عنوان، واحد سازمانی، شهر و نوع همکاری را وارد کنید.
2. دورکاری، الزام رزومه و پاداش اختصاصی را مشخص کنید.
3. زمان باز شدن موقعیت را تعیین کنید.

### نمونهٔ عملی

پاداش معرفی تراشکار دقیق در اراک طبق قاعدهٔ ویژهٔ همین شغل هفت میلیون تومان است. پاداش پایهٔ کارگاه پنج میلیون تومان می‌ماند.

پس از باز کردن موقعیت، بررسی کنید که عضو مجاز روی کارت شغل هفت میلیون تومان می‌بیند. اگر مبلغ پایه آمده، برنامه و پاداش ویژهٔ شغل را بررسی کنید.

### بررسی نتیجه

موقعیت‌های باز در برنامهٔ مرتبط به همکاران دیده می‌شوند. اگر موقعیتی پیدا نیست، وضعیت آن، برنامه و عضویت فرد را بررسی کنید.

> **نکتهٔ کاربردی**
>
> ممکن است پاداش یک نقش با مقدار پیش‌فرض برنامه فرق داشته باشد. پیش از اشتراک‌گذاری، مبلغ آگهی را با مبلغ مدنظر بسنجید.

### رابط‌ها و ابزارهای این کار

- [`POST /v1/jobs`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=api&item=post+%2Fv1%2Fjobs)
- [`GET /v1/jobs/{job_id}/preview`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=api&item=get+%2Fv1%2Fjobs%2F%7Bjob_id%7D%2Fpreview)
- [`GET /v1/me/jobs`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=api&item=get+%2Fv1%2Fme%2Fjobs)
- [`moaref.get_job`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=tools&item=read+moaref.get_job)
- [`moaref.list_referable_jobs`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=tools&item=read+moaref.list_referable_jobs)

[صفحهٔ تعاملی](../../explore.html?lang=fa#guide/referable-jobs) · [همهٔ قابلیت‌ها](features.md)

<a id="topic-share-link"></a>

## ساخت لینک معرفی شخصی

<p align="center"><img src="../figures/guide-share-link.svg" alt="ساخت لینک معرفی شخصی" width="496"></p>

همکار واجد شرایط پس از پذیرش قوانین، یک موقعیت را در پرتال همکاران باز می‌کند.

### مراحل انجام

1. شرح شغل و پاداش را بررسی کنید.
2. لینک شخصی بسازید، در صورت وجود کمپین را انتخاب کنید و لینک را برای متقاضی بفرستید.

### نمونهٔ عملی

لیلا و امیر هر دو موقعیت تراشکاری اراک را به اشتراک می‌گذارند. لیلا برای کمپین معرفی بهار لینک خودش را می‌خواهد.

در فهرست لینک‌های لیلا، کمپین و شغل را تطبیق دهید و لینک او را از همان‌جا بردارید. ساخت لینک هنوز به معنی استخدام یا تعلق پاداش نیست.

### بررسی نتیجه

منبع معرفی در لینک ثبت می‌شود. لینک قدیمی را در پرتال لغو کنید. فرستادن لینک به‌تنهایی استخدام یا پاداش ایجاد نمی‌کند.

> **نکتهٔ کاربردی**
>
> پیوند همکار به نام خود او ثبت می‌شود. پیوند موقعیت و پویش مدنظر را از حساب خودتان بسازید.

### رابط‌ها و ابزارهای این کار

- [`GET /v1/me/jobs`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=api&item=get+%2Fv1%2Fme%2Fjobs)
- [`POST /v1/me/share-links`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=api&item=post+%2Fv1%2Fme%2Fshare-links)
- [`GET /v1/me/share-links`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=api&item=get+%2Fv1%2Fme%2Fshare-links)
- [`moaref.get_share_link`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=tools&item=write+moaref.get_share_link)
- [`moaref.list_my_share_links`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=tools&item=read+moaref.list_my_share_links)

[صفحهٔ تعاملی](../../explore.html?lang=fa#guide/share-link) · [همهٔ قابلیت‌ها](features.md)

<a id="topic-direct-referral"></a>

## معرفی مستقیم

<p align="center"><img src="../figures/guide-direct-referral.svg" alt="معرفی مستقیم" width="496"></p>

وقتی برنامه معرفی مستقیم را مجاز کرده، شرایط پذیرفته شده و سهمیهٔ روزانه باقی مانده است، همکار بخش «معرفی» را باز می‌کند.

### مراحل انجام

1. موقعیت را انتخاب کنید.
2. با اجازهٔ فرد، نام و شمارهٔ همراه او را وارد و رابطه یا توصیه‌تان را شرح دهید.
3. پیش از ثبت، اطلاعات را مرور کنید.

### نمونهٔ عملی

مونا با اجازهٔ همکار سابقش رضا، موقعیت برنامه‌ریز تولید را انتخاب می‌کند و توضیح می‌دهد که با هم برنامهٔ هفتگی دستگاه‌ها را تنظیم می‌کردند.

پیش از ثبت، شمارهٔ همراه رضا را بررسی کنید. پاسخ او را در «معرفی‌های من» دنبال کنید. دعوت در انتظار هنوز تأیید رضا را لازم دارد.

### بررسی نتیجه

متقاضی باید دعوت را تأیید کند. وضعیت را در «معرفی‌های من» ببینید و پیش از معرفی نفر بعد سهمیه را بررسی کنید.

> **نکتهٔ کاربردی**
>
> پیش از ثبت، شمارهٔ همراه را دوباره بخوانید. جابه‌جایی یک رقم ممکن است معرفی را به فرد دیگری نسبت دهد.

### رابط‌ها و ابزارهای این کار

- [`POST /v1/me/referrals`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=api&item=post+%2Fv1%2Fme%2Freferrals)
- [`GET /v1/me/referrals/{referral_id}`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=api&item=get+%2Fv1%2Fme%2Freferrals%2F%7Breferral_id%7D)
- [`moaref.refer_candidate`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=tools&item=outward+moaref.refer_candidate)
- [`moaref.get_my_referrals`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=tools&item=read+moaref.get_my_referrals)

[صفحهٔ تعاملی](../../explore.html?lang=fa#guide/direct-referral) · [همهٔ قابلیت‌ها](features.md)

<a id="topic-referral-pipeline"></a>

## پیگیری پیشرفت استخدام

<p align="center"><img src="../figures/guide-referral-pipeline.svg" alt="پیگیری پیشرفت استخدام" width="496"></p>

کارشناس جذب پس از دریافت معرفی، بخش «معرفی‌ها» یا برد آن را باز می‌کند.

### مراحل انجام

1. نام فرد یا شغل را جست‌وجو کنید، پرونده را باز کنید و مسئولیت آن را بپذیرید.
2. یادداشت بگذارید و مرحلهٔ واقعی را ثبت کنید.
3. هنگام ثبت استخدام، تاریخ شروع و پایان دورهٔ آزمایشی را کنترل کنید.

### نمونهٔ عملی

روز شروع به کار نیروی تازه از اول ژوئیه به هشتم ژوئیه منتقل می‌شود. کارشناس همان معرفی قبلی را باز می‌کند و تاریخ جدید پایان دورهٔ آزمایشی را با منابع انسانی تطبیق می‌دهد.

پیش از ارزیابی پاداش، تاریخ استخدام و پایان دورهٔ آزمایشی در سابقهٔ معرفی را با پروندهٔ اصلاح‌شدهٔ استخدام مقایسه کنید.

### بررسی نتیجه

تصمیم در سوابق معرفی ثبت می‌شود. پاداش مرتبط و موارد نیازمند بررسی را پیش از ادامه بررسی کنید.

> **نکتهٔ کاربردی**
>
> اگر روز شروع تغییر کرده، پایان دورهٔ آزمایشی را هم بررسی کنید. پیش از سنجش پاداش، هر دو تاریخ را با پرونده تطبیق دهید.

### رابط‌ها و ابزارهای این کار

- [`GET /v1/referrals/{referral_id}`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=api&item=get+%2Fv1%2Freferrals%2F%7Breferral_id%7D)
- [`POST /v1/referrals/{referral_id}/status`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=api&item=post+%2Fv1%2Freferrals%2F%7Breferral_id%7D%2Fstatus)
- [`GET /v1/rewards`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=api&item=get+%2Fv1%2Frewards)
- [`moaref.get_referral_timeline`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=tools&item=read+moaref.get_referral_timeline)
- [`moaref.get_referral`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=tools&item=read+moaref.get_referral)

[صفحهٔ تعاملی](../../explore.html?lang=fa#guide/referral-pipeline) · [همهٔ قابلیت‌ها](features.md)

<a id="topic-review-queue"></a>

## بررسی تعارض و معرفی تکراری

<p align="center"><img src="../figures/guide-review-queue.svg" alt="بررسی تعارض و معرفی تکراری" width="496"></p>

بازبین مجاز منابع انسانی برای موارد تکراری، رابطهٔ طرفین یا تعارض منافع وارد «صف بررسی» می‌شود.

### مراحل انجام

1. معرفی علامت‌خورده را باز و شواهد را مقایسه کنید.
2. تصمیم و دلیل آن را وارد و تأیید کنید.
3. در صورت نیاز، کنار گذاشتن فرد از هیئت مصاحبه را در پرونده ثبت کنید.

### نمونهٔ عملی

ندا دوشنبه فردی را معرفی کرد و بهرام همان فرد را سه‌شنبه معرفی کرد. هر دو معرفی در مهلت مقرر تأیید شدند اما تأیید معرفی بهرام زودتر رسید.

مبنای تصمیم، نخستین ثبت واجد شرایط یعنی معرفی دوشنبهٔ نداست. دلیل تصمیم دربارهٔ تکرار را با هر دو تاریخ بنویسید. اگر هشداری دربارهٔ رابطهٔ افراد هم هست، آن را با شواهد خودش بررسی کنید.

### بررسی نتیجه

بررسی به همان مورد رسیدگی می‌کند. سایر هشدارها و توقف پاداش را جداگانه بررسی کنید. دلیل را طوری بنویسید که در اعتراض قابل پیگیری باشد.

> **نکتهٔ کاربردی**
>
> اگر دو نفر مدعی یک معرفی‌اند، سوابق اصلی و شرایط برنامه را مقایسه کنید. بنویسید کدام رویداد و تاریخ مبنای تصمیم بوده است.

### رابط‌ها و ابزارهای این کار

- [`GET /v1/review-queue`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=api&item=get+%2Fv1%2Freview-queue)
- [`GET /v1/referrals/{referral_id}`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=api&item=get+%2Fv1%2Freferrals%2F%7Breferral_id%7D)
- [`POST /v1/referrals/{referral_id}/duplicate-decision`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=api&item=post+%2Fv1%2Freferrals%2F%7Breferral_id%7D%2Fduplicate-decision)
- [`moaref.list_review_queue`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=tools&item=read+moaref.list_review_queue)
- [`moaref.get_referral_timeline`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=tools&item=read+moaref.get_referral_timeline)

[صفحهٔ تعاملی](../../explore.html?lang=fa#guide/review-queue) · [همهٔ قابلیت‌ها](features.md)

<a id="topic-reward-triage"></a>

## بررسی استحقاق پاداش

<p align="center"><img src="../figures/guide-reward-triage.svg" alt="بررسی استحقاق پاداش" width="496"></p>

منابع انسانی با رسیدن پایان دورهٔ آزمایشی از پیشخوان یا «پاداش‌ها ← مهلت‌ها» شروع می‌کند.

### مراحل انجام

1. پاداش را باز و تاریخ استحقاق را با سابقهٔ اشتغال مقایسه کنید.
2. ادامهٔ همکاری را فقط پس از بررسی تأیید کنید.
3. ببینید برنامه ادامهٔ اشتغال هر دو نفر را لازم می‌داند یا خیر.

### نمونهٔ عملی

دورهٔ آزمایشی کیان تمام شده ولی وضعیت فعلی اشتغالش در پروندهٔ منابع انسانی نیامده است. پاداش معرف او در فهرست سررسیدهاست.

با ذکر مدرک ناقص به‌عنوان دلیل، پرداخت را متوقف کنید. تا احراز ادامهٔ اشتغال، این پاداش را وارد فهرست حقوق نکنید.

### بررسی نتیجه

پاداش واجد شرایط وارد فرایند تأیید می‌شود. در صورت کمبود مدرک، بازبین می‌تواند با ثبت دلیل پرداخت را متوقف کند. پاداش متوقف‌شده وارد فهرست حقوق نمی‌شود.

> **نکتهٔ کاربردی**
>
> رسیدن تاریخ استحقاق به‌تنهایی ادامهٔ همکاری را ثابت نمی‌کند. وضعیت اشتغال همهٔ افراد مشمول قاعده را بررسی کنید.

### رابط‌ها و ابزارهای این کار

- [`GET /v1/rewards/{reward_id}`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=api&item=get+%2Fv1%2Frewards%2F%7Breward_id%7D)
- [`POST /v1/rewards/{reward_id}/hold`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=api&item=post+%2Fv1%2Frewards%2F%7Breward_id%7D%2Fhold)
- [`POST /v1/rewards/{reward_id}/confirm-employment`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=api&item=post+%2Fv1%2Frewards%2F%7Breward_id%7D%2Fconfirm-employment)
- [`moaref.list_rewards`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=tools&item=read+moaref.list_rewards)
- [`moaref.get_reward`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=tools&item=read+moaref.get_reward)

[صفحهٔ تعاملی](../../explore.html?lang=fa#guide/reward-triage) · [همهٔ قابلیت‌ها](features.md)

<a id="topic-reward-approval"></a>

## تأیید پاداش

<p align="center"><img src="../figures/guide-reward-approval.svg" alt="تأیید پاداش" width="496"></p>

تأییدکنندهٔ مجاز در «پاداش‌ها» یک مورد واجد شرایط را باز می‌کند.

### مراحل انجام

1. مبلغ و تاریخ استحقاق را با برنامه و معرفی تطبیق دهید.
2. توقف‌ها و اصلاحات قبلی را ببینید.
3. پاداش را تأیید یا رد کنید و دلیل خواسته‌شده را بنویسید.

### نمونهٔ عملی

پیش از آنکه پاداش ویژهٔ تراشکار به شش میلیون تومان تغییر کند، برای یک معرفی هفت میلیون تومان ثبت شده بود. تأییدکننده مبلغ قبلی را روی پاداش واجد شرایط می‌بیند.

شرایط حاکم بر آن معرفی و هر اصلاح ثبت‌شده را بررسی کنید. اگر مبلغ هفت میلیون تأیید می‌شود و مانعی نمانده است، بازبین می‌تواند همان مبلغ را برای پرداخت تأیید کند.

### بررسی نتیجه

پاداش تأییدشده در صورت نداشتن توقف آمادهٔ ورود به حقوق است. پیش از تغییر تصمیم، تاریخچه را بخوانید.

> **نکتهٔ کاربردی**
>
> اگر مبلغ با آگهی امروز فرق دارد، شرایط زمان معرفی و اصلاحات ثبت‌شده را بررسی کنید.

### رابط‌ها و ابزارهای این کار

- [`GET /v1/rewards/{reward_id}`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=api&item=get+%2Fv1%2Frewards%2F%7Breward_id%7D)
- [`GET /v1/programs/{program_id}/terms/{version}`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=api&item=get+%2Fv1%2Fprograms%2F%7Bprogram_id%7D%2Fterms%2F%7Bversion%7D)
- [`POST /v1/rewards/{reward_id}/approve`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=api&item=post+%2Fv1%2Frewards%2F%7Breward_id%7D%2Fapprove)
- [`moaref.get_reward`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=tools&item=read+moaref.get_reward)
- [`moaref.get_program_terms`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=tools&item=read+moaref.get_program_terms)

[صفحهٔ تعاملی](../../explore.html?lang=fa#guide/reward-approval) · [همهٔ قابلیت‌ها](features.md)

<a id="topic-payroll-batch"></a>

## خروجی و تطبیق حقوق

<p align="center"><img src="../figures/guide-payroll-batch.svg" alt="خروجی و تطبیق حقوق" width="496"></p>

مسئول حقوق با پاداش‌های تأییدشده و الگوی آماده در «تنظیمات ← حقوق» وارد بخش حقوق می‌شود.

### مراحل انجام

1. برای دورهٔ پرداخت یک دسته بسازید و الگو را انتخاب کنید.
2. ردیف‌ها را مرور کنید و خروجی بگیرید.
3. پس از پرداخت واقعی، موارد پرداخت‌نشده را مشخص و بقیه را تسویه‌شده ثبت کنید.

### نمونهٔ عملی

واحد حقوق برای این ماه ۱۲ پاداش خروجی گرفته است. گزارش پرداخت دو ردیف ناموفق در همان دسته نشان می‌دهد.

شناسهٔ دسته را تطبیق دهید و دو ردیف را در فهرست پرداخت‌نشده‌ها قرار دهید. فقط ده ردیف باید پرداخت‌شده ثبت شود. دو ردیف ناموفق را برای پیگیری نگه دارید.

### بررسی نتیجه

خروجی مبلغ‌ها را قفل می‌کند. باز کردن دوباره فایل قبلی را باطل می‌کند و به خروجی جدید نیاز دارد. ثبت پرداخت سوابق را تغییر می‌دهد و ممکن است به معرفان اطلاع دهد.

> **نکتهٔ کاربردی**
>
> شناسهٔ خروجی را کنار پاسخ حقوق و دستمزد نگه دارید. پیش از ثبت پرداخت‌ها، ردیف‌های پرداخت‌نشده را جدا تطبیق دهید.

### رابط‌ها و ابزارهای این کار

- [`GET /v1/payroll-batches/{batch_id}`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=api&item=get+%2Fv1%2Fpayroll-batches%2F%7Bbatch_id%7D)
- [`POST /v1/payroll-batches/{batch_id}/export`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=api&item=post+%2Fv1%2Fpayroll-batches%2F%7Bbatch_id%7D%2Fexport)
- [`POST /v1/payroll-batches/{batch_id}/mark-paid`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=api&item=post+%2Fv1%2Fpayroll-batches%2F%7Bbatch_id%7D%2Fmark-paid)
- [`moaref.list_payroll_batches`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=tools&item=read+moaref.list_payroll_batches)

[صفحهٔ تعاملی](../../explore.html?lang=fa#guide/payroll-batch) · [همهٔ قابلیت‌ها](features.md)

<a id="topic-appeals"></a>

## رسیدگی به اعتراض

<p align="center"><img src="../figures/guide-appeals.svg" alt="رسیدگی به اعتراض" width="496"></p>

همکار از «معرفی‌های من» یا «پاداش‌های من» شروع می‌کند و بازبین مجاز به «اعتراض‌ها» می‌رود.

### مراحل انجام

1. اختلاف دربارهٔ انتساب معرفی، رد پاداش یا مبلغ را شرح و اعتراض را ثبت کنید.
2. بازبین پروندهٔ مرتبط را باز می‌کند و پس از بررسی شواهد، تصمیم و دلیل آن را ثبت می‌کند.

### نمونهٔ عملی

سارا انتظار پاداش ویژهٔ هفت میلیون تومانی شغل را داشته اما پنج میلیون می‌بیند. در اعتراضش عنوان شغل، تاریخ ثبت و ارجاع به شرایط اولیه را می‌آورد.

بازبین باید توضیح دهد کدام قاعده تکلیف اختلاف دو میلیون تومانی را روشن می‌کند. پیش از خروجی بعدی حقوق، هر اصلاح را روی پاداش سارا بررسی کنید.

### بررسی نتیجه

نتیجه و دلیل برای معرف قابل پیگیری است. پیش از خروجی بعدی حقوق، پاداش تحت تأثیر تصمیم را بررسی کنید.

> **نکتهٔ کاربردی**
>
> تاریخ، پرونده و مبلغ مورد اختلاف را دقیق بنویسید. فقط اطلاعات شخصی لازم برای رسیدگی به همین اعتراض را بیاورید.

### رابط‌ها و ابزارهای این کار

- [`POST /v1/me/appeals`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=api&item=post+%2Fv1%2Fme%2Fappeals)
- [`GET /v1/appeals`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=api&item=get+%2Fv1%2Fappeals)
- [`POST /v1/appeals/{appeal_id}/decide`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=api&item=post+%2Fv1%2Fappeals%2F%7Bappeal_id%7D%2Fdecide)
- [`moaref.list_appeals`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=tools&item=read+moaref.list_appeals)
- [`moaref.get_reward`](../../../apps/web/public/reference/index.html?lang=fa&product=moaref&section=tools&item=read+moaref.get_reward)

[صفحهٔ تعاملی](../../explore.html?lang=fa#guide/appeals) · [همهٔ قابلیت‌ها](features.md)

[معرفی](index.md) · **امکانات** · [دستیار و عامل‌ها](agents.md) · [رابط‌ها](interfaces.md) · [راه‌اندازی](deployment.md)
