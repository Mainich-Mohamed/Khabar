export const strings = {
  en: {
    wordmark: 'Khabar',
    languageGroup: 'Language',
    home: 'Khabar, back to top',
    hero: {
      tagline: 'The news, read for you',
      headline: 'Three short news emails a day. Every source linked',
      subheadline:
        'Khabar reads 33 trusted outlets, merges the stories about the same event, and sends you a short brief. No app, no scrolling',
    },
    outlets: { title: 'Khabar reads these outlets, and more' },
    what: {
      title: 'What you get',
      stops: [
        { time: '07:00', name: 'Morning brief', body: 'The top story first, then every topic in a few lines, with sources' },
        { time: '16:00', name: 'Afternoon update', body: "Only what's new since the morning" },
        { time: '20:00', name: 'Evening brief', body: "The day in full, without repeating this morning's stories" },
        { time: 'Sunday 20:30', name: 'Khabar Artificial Expert', body: 'It rereads everything Khabar sent you that week, and explains what it means' },
      ],
    },
    trust: {
      title: 'Why you can trust it',
      points: [
        { title: 'One event, one story', body: 'When five outlets cover the same event, you read it once, with all five links' },
        { title: 'Facts only from the articles', body: 'An AI writes each summary from the articles themselves. A story only one outlet reports is marked single source' },
        { title: "Links that can't be made up", body: 'The AI never writes links. Khabar attaches the real article links itself' },
        { title: "An expert that can't invent events", body: 'On Sunday, the Khabar Artificial Expert works only from stories Khabar already sent you' },
      ],
      example: {
        label: 'Example of two stories in a brief',
        singleSource: 'single source',
        items: [
          {
            title: 'Rabat opens its new tram line',
            summary: "Two new lines connect the city's outer districts to the centre, local authorities say.",
            sources: ['Hespress', 'Médias24', 'TelQuel'],
            single: false,
          },
          {
            title: 'Agadir port plans a larger fishing terminal',
            summary: 'The port authority says work could start next year.',
            sources: ['Médias24'],
            single: true,
          },
        ],
      },
    },
    faq: {
      title: 'Questions',
      items: [
        { q: 'Is Khabar free ?', a: 'Yes. Khabar is free' },
        { q: 'Which topics does it cover ?', a: 'Six: geopolitics, Morocco, economy, tech and AI, software engineering, and science and engineering' },
        { q: 'Which language are the briefs in ?', a: "English or Arabic, as you choose when you sign up. If you choose Arabic, you'll get Sunday's analysis once it's available in Arabic. Links open the original articles in their own language, which may be English, French or Arabic" },
        { q: 'Who writes the briefs ?', a: 'An AI model writes each summary from the articles Khabar reads. It never writes the links: Khabar attaches the real article links itself' },
        { q: 'Why do I need to confirm my email ?', a: 'So no one can sign you up without asking you. Tap the link we send you and the briefs start' },
        { q: 'How do I unsubscribe ?', a: 'Every email has an unsubscribe link at the bottom. One tap and the emails stop' },
        { q: 'What do you do with my email ?', a: 'We use it only to send you the briefs. We never sell or share it' },
      ],
    },
    final: {
      title: 'Get the next brief in your inbox',
      body: 'Three short emails a day, and one analysis on Sunday. 100% Free.',
    },
    footer: {
      source: 'Source code on GitHub',
      privacy: 'Privacy',
    },
    privacy: {
      back: 'Back to Khabar',
      title: 'Privacy',
      updated: 'Last updated: 2 December 2026',
      intro: 'Khabar collects as little as it can. Here is exactly what we keep, and why.',
      sections: [
        {
          title: 'What we keep',
          body: 'Your email address, the brief language you chose, and the dates you signed up, confirmed and unsubscribed. To block abuse, each signup attempt also leaves a scrambled fingerprint of your IP address and email, which cannot be turned back into either.',
        },
        {
          title: 'Why',
          body: 'To send you the briefs you asked for, and to stop bots and repeated signups. Nothing else: no ads, and no profiling.',
        },
        {
          title: 'Who handles it',
          body: "We don't sell or share your data. A few services do the work for us: Neon stores the database, Render runs the signup service, Cloudflare serves this site, and Gmail sends the emails.",
        },
        {
          title: 'How long',
          body: 'Signups that are never confirmed are deleted after 7 days, and the signup fingerprints after 2 days. If you unsubscribe, the emails stop at once. We keep your address marked as unsubscribed so it is never emailed again by mistake.',
        },
        {
          title: 'On this site',
          body: 'No cookies, no analytics, no trackers. Your browser only remembers the language you picked.',
        },
        {
          title: 'Your choices',
          body: 'Every brief has an unsubscribe link. To see, correct or delete your data, reply to any email from Khabar.',
        },
      ],
    },
    form: {
      emailLabel: 'Your email',
      briefLangLabel: 'Brief language',
      submit: 'Send me the news',
      sending: 'Sending…',
      successTitle: 'Check your inbox',
      successBody: "We sent you a link. Tap it to start receiving Khabar. Can't find it? Look in your spam folder.",
      arabicNote: "Daily briefs arrive in Arabic. We'll send Sunday's analysis once it's available in Arabic.",
      sentTo: 'Sent to',
      successNewest: 'Got more than one email? Use the newest.',
      changeEmail: 'Wrong email? Change it',
      retrying: 'Still trying…',
      errors: {
        invalid: 'Enter a full email address, like name@example.com.',
        network: "We couldn't reach Khabar, so your signup may not have gone through. Check your connection and try again.",
        server: 'Something went wrong on our side. Try again in a few minutes.',
        saved_not_sent: "We saved your signup but couldn't send the email. Try again in a few minutes.",
        verification_failed: "Part of the form may have been filled in automatically, so it wasn't sent. Check your email address and press the button again.",
        verification_failed_again: "It still didn't go through. Try another browser, or turn off autofill for this page.",
        rate_limited_hour: 'Too many attempts. Try again in an hour.',
        rate_limited_day: 'Too many attempts today. Try again tomorrow.',
      },
    },
  },
  ar: {
    wordmark: 'خبر',
    languageGroup: 'اللغة',
    home: 'خبر، العودة إلى الأعلى',
    hero: {
      tagline: 'نقرأ الأخبار بدلًا منك',
      headline: 'ثلاث رسائل إخبارية قصيرة في اليوم، ولكل خبر رابط مصدره',
      subheadline: 'نقرأ 33 مصدرًا موثوقًا، ونضمّ ما يُنشر عن الحدث الواحد في خبر واحد، ثم نرسل إليك ملخصًا قصيرًا. بلا تطبيق وبلا سكرول',
    },
    outlets: { title: 'يقرأ خبر هذه المصادر وغيرها' },
    what: {
      title: 'ما يصلك',
      stops: [
        { time: '07:00', name: 'ملخص الصباح', body: 'أهم خبر في البداية، ثم بقية المواضيع في أسطر قليلة مع مصادرها' },
        { time: '16:00', name: 'مستجدّات بعد الظهر', body: 'ما استجدّ منذ الصباح فقط' },
        { time: '20:00', name: 'ملخص المساء', body: 'حصيلة اليوم كاملة، دون تكرار ما قرأته صباحًا' },
        { time: 'الأحد 20:30', name: 'خبير خبر الاصطناعي', body: 'يعيد قراءة كل ما أرسلناه إليك خلال الأسبوع، ويشرح لك دلالته' },
      ],
    },
    trust: {
      title: 'لماذا تثق بنا',
      points: [
        { title: 'خبر واحد لكل حدث', body: 'إذا غطّت خمسة مصادر الحدث نفسه، قرأته مرة واحدة ومعه روابطها الخمسة' },
        { title: 'لا معلومة من خارج المقالات', body: 'يكتب الذكاء الاصطناعي كل ملخص اعتمادًا على المقالات وحدها، وإذا انفرد مصدر واحد بخبر، أشرنا إليه بعبارة «مصدر واحد»' },
        { title: 'روابط لا مجال لاختلاقها', body: 'لا يكتب الذكاء الاصطناعي أي رابط، بل نضيف نحن روابط المقالات الأصلية' },
        { title: 'خبير لا يختلق الأحداث', body: 'يوم الأحد، لا يعتمد خبير خبر الاصطناعي إلا على أخبار سبق أن أرسلناها إليك' },
      ],
      example: {
        label: 'مثال: خبران كما يظهران في الملخص',
        singleSource: 'مصدر واحد',
        items: [
          {
            title: 'الرباط تفتتح خط ترامواي جديدًا',
            summary: 'خطان جديدان يربطان الأحياء البعيدة بوسط المدينة، وفق السلطات المحلية.',
            sources: ['Hespress', 'Médias24', 'TelQuel'],
            single: false,
          },
          {
            title: 'ميناء أكادير يعتزم إنشاء محطة صيد أكبر',
            summary: 'تقول إدارة الميناء إن الأشغال قد تنطلق العام المقبل.',
            sources: ['Médias24'],
            single: true,
          },
        ],
      },
    },
    faq: {
      title: 'أسئلة شائعة',
      items: [
        { q: 'هل الاشتراك في خبر مجاني؟', a: 'نعم، مجاني تمامًا' },
        { q: 'ما المواضيع التي يغطيها؟', a: 'ستة مواضيع: السياسة الدولية، والمغرب، والاقتصاد، والتكنولوجيا والذكاء الاصطناعي، وهندسة البرمجيات، والعلوم والهندسة' },
        { q: 'بأي لغة تصل الملخصات؟', a: 'بالإنجليزية أو بالعربية، حسب اختيارك عند الاشتراك. وإن اخترت العربية، فسيصلك تحليل الأحد حين يتوفر بها. وتفتح الروابط المقالات الأصلية بلغتها، وقد تكون بالإنجليزية أو الفرنسية أو العربية' },
        { q: 'من يكتب الملخصات؟', a: 'يكتبها نموذج ذكاء اصطناعي اعتمادًا على المقالات التي نجمعها، لكنه لا يكتب الروابط، بل نضيف نحن روابط المقالات الأصلية' },
        { q: 'لماذا عليّ تأكيد بريدي؟', a: 'حتى لا يسجّلك أحد دون إذنك. اضغط على الرابط الذي سنرسله إليك، وتصلك الملخصات بعدها' },
        { q: 'كيف ألغي الاشتراك؟', a: 'في أسفل كل رسالة رابط لإلغاء الاشتراك. ضغطة واحدة وتتوقف الرسائل' },
        { q: 'ماذا تفعلون ببريدي؟', a: 'لا نستخدمه إلا لإرسال الملخصات إليك، ولا نبيعه ولا نشاركه مع أحد' },
      ],
    },
    final: {
      title: 'ليصلك الملخص القادم إلى بريدك',
      body: 'ثلاث رسائل قصيرة في اليوم، وتحليل كل أحد. مجانًا بالكامل.',
    },
    footer: {
      source: 'الشيفرة المصدرية على GitHub',
      privacy: 'الخصوصية',
    },
    privacy: {
      back: 'العودة إلى الصفحة الرئيسية',
      title: 'الخصوصية',
      updated: 'آخر تحديث: 2 ديسمبر 2026',
      intro: 'لا نجمع إلا أقل القليل. إليك ما نحتفظ به بالضبط، ولماذا نحتاج إليه.',
      sections: [
        {
          title: 'ما نحتفظ به',
          body: 'بريدك الإلكتروني، ولغة الملخص التي اخترتها، وتواريخ اشتراكك وتأكيده وإلغائه. ولنحمي الاشتراك من العبث، نحفظ مع كل محاولة اشتراك بصمةً لعنوان IP ولبريدك، لا يمكن أن نستخرج منها أيًّا منهما.',
        },
        {
          title: 'لماذا',
          body: 'لنرسل إليك الملخصات التي طلبتها، ولنصدّ البرامج الآلية والاشتراكات المتكررة. لا نستعملها في إعلانات، ولا نحلّل بها اهتماماتك.',
        },
        {
          title: 'من يطّلع عليها',
          body: 'لا نبيع بياناتك ولا نشاركها. ونعتمد على بضع خدمات: Neon لقاعدة البيانات، وRender لخدمة الاشتراك، وCloudflare لهذا الموقع، وGmail لإرسال الرسائل.',
        },
        {
          title: 'إلى متى نحتفظ بها',
          body: 'نحذف الاشتراكات غير المؤكدة بعد 7 أيام، وبصمات محاولات الاشتراك بعد يومين. وإذا ألغيت اشتراكك، تتوقف الرسائل فورًا، ونُبقي بريدك في قائمة الملغين حتى لا تصلك رسائلنا مرة أخرى بالخطأ.',
        },
        {
          title: 'في هذا الموقع',
          body: 'لا كوكيز، ولا أدوات إحصاء أو تتبّع. كل ما يحفظه متصفحك هو اللغة التي اخترتها.',
        },
        {
          title: 'خياراتك',
          body: 'في كل ملخص رابط لإلغاء الاشتراك. وإذا أردت الاطلاع على بياناتك أو تصحيحها أو حذفها، فردّ على أي رسالة منا.',
        },
      ],
    },
    form: {
      emailLabel: 'بريدك الإلكتروني',
      briefLangLabel: 'لغة الملخص',
      submit: 'أرسلوا لي الأخبار',
      sending: 'جارٍ الإرسال…',
      successTitle: 'تفقّد بريدك',
      successBody: 'أرسلنا إليك رابطًا، اضغط عليه ليبدأ وصول الملخصات. إن لم تجده، فابحث في مجلد الرسائل غير المرغوب فيها.',
      arabicNote: 'تصلك الملخصات اليومية بالعربية. أما تحليل الأحد فسنرسله إليك حين يتوفر بالعربية.',
      sentTo: 'أرسلنا الرابط إلى',
      successNewest: 'وصلتك أكثر من رسالة؟ افتح أحدثها.',
      changeEmail: 'أخطأت في كتابة بريدك؟ صحّحه',
      retrying: 'ما زلنا نحاول…',
      errors: {
        invalid: 'أدخل بريدًا إلكترونيًا كاملًا، مثل \u2066name@example.com\u2069.',
        network: 'تعذّر الاتصال بنا، فربما لم يكتمل اشتراكك. تحقّق من اتصالك بالإنترنت وأعد المحاولة.',
        server: 'حدث خلل عندنا. أعد المحاولة بعد دقائق.',
        saved_not_sent: 'سجّلنا اشتراكك، لكن تعذّر إرسال رسالة التأكيد إليك. أعد المحاولة بعد دقائق.',
        verification_failed: 'ربما ملأ متصفحك جزءًا من النموذج تلقائيًا، فلم يُرسَل طلبك. تأكّد من عنوان بريدك واضغط الزر مرة أخرى.',
        verification_failed_again: 'تعذّر الإرسال مرة أخرى. جرّب متصفحًا آخر، أو أوقف الملء التلقائي في هذه الصفحة.',
        rate_limited_hour: 'حاولت مرات كثيرة. أعد المحاولة بعد ساعة.',
        rate_limited_day: 'حاولت مرات كثيرة اليوم. أعد المحاولة غدًا.',
      },
    },
  },
} as const
