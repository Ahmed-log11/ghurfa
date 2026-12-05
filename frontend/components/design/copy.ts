// All text of the design flow, Arabic and English.

export const COPY = {
  ar: {
    saved: 'محفوظ', langBtn: 'EN', account: 'الحساب', stepsLabel: 'خطوات التصميم', step: 'الخطوة', of: 'من', back: 'رجوع', next: 'التالي', finish: 'خلصت ✓',
    labels: ['الغرفة', 'الأبواب والشبابيك', 'الأسئلة', 'الذوق', 'الفريق يشتغل', 'غرفتك', 'التسوق'],
    titles: ['قِس غرفتك.', 'تأكد من الأبواب والشبابيك.', 'كم سؤال سريع.', 'ورّنا ذوقك.', 'الفريق يصمم غرفتك.', 'غرفتك جاهزة.', 'قائمة الشراء.'],
    subs: [
      'المقاسات من المتر، والصور لكل جدار. ما نخمّن أي مقاس من صورة.',
      'هذا اللي لقيناه في صورك. أكّد كل واحد أو حرّكه لمكانه الصح.',
      'عشان نصمم لك ولأهل البيت، مو غرفة عامة.',
      'اختر الألوان، وحط صور من Pinterest تعجبك. نفهم منها ذوقك.',
      'المنسّق يختار قطع حقيقية من متاجر سعودية، والحل يرتبها بالمقاسات.',
      'شوفها 3D، أو رندر لغرفتك أنت، أو المخطط.',
      'كل قطعة بسعرها ومتجرها، ومقاساتها من الكتالوج.',
    ],
    cm: 'سم', sar: 'ر.س',
    // 1
    roomType: 'نوع الغرفة', types: ['غرفة نوم', 'مجلس', 'صالة', 'غرفة أطفال', 'مكتب'],
    dims: 'المقاسات من المتر', dimLabels: ['العرض', 'الطول', 'الارتفاع'], noGuess: 'المقاسات منك أنت. الصور بس عشان نعرف وين الأبواب والشبابيك.',
    photos: 'صور الجدران · ٢ إلى ٤', wall: 'جدار', addPhoto: 'أضف صورة', removePhoto: 'احذف الصورة', planTitle: 'المخطط', area: 'المساحة',
    dimsError: 'اكتب العرض والطول والارتفاع (بين ١٠٠ و ٢٠٠٠ سم).', photosError: 'أضف صورتين على الأقل.',
    // 2
    wallPhoto: 'صورة الجدار مع اللي اكتشفناه', door: 'باب', window: 'شباك', ac: 'مكيف', sure: 'متأكدين', notSure: 'غير متأكدين',
    confirm: 'تأكيد', confirmed: 'مؤكد ✓', move: 'تحريك', addMissing: 'فاتنا شي؟ أضفه', openingsError: 'أكّد كل الأبواب والشبابيك قبل ما تكمل.',
    // 3
    qWho: 'مين يستخدم الغرفة؟', who: ['أنا', 'زوجين', 'أطفال', 'ضيوف'], qBudget: 'الميزانية', qPriorities: 'وش أهم شي لك؟',
    prios: ['تخزين', 'دفء', 'مكتب للعمل', 'إضاءة', 'مساحة'], qPrayer: 'مكان للصلاة', qPrayerSub: 'نحطه باتجاه القبلة، ونخليه فاضي.',
    qChatHint: 'تبي تجاوب بالكلام؟ افتح المساعد تحت.',
    // 4
    palTitle: 'لوحة الألوان', palettes: ['رملي دافي', 'زيتوني هادي', 'أبيض وخشب', 'أزرق ليلي'],
    inspTitle: 'صور تعجبك من Pinterest', pinPh: 'الصق رابط بورد أو صورة من Pinterest', add: 'أضف', upload: 'ارفع صورة', remove: 'احذف الصورة', inspAlt: 'صورة إلهام',
    pinBad: 'الرابط لازم يكون من pinterest.com أو pin.it', pinAdded: 'انضاف الرابط. نقرأ الصور منه أول ما نربط الباك إند.',
    dataNote: 'الصور نستخدمها بس عشان نفهم ذوقك.', readTitle: 'اللي فهمناه من ذوقك',
    tags: ['خشب دافي', 'ألوان هادية', 'بساطة', 'أقمشة ناعمة', 'إضاءة خافتة'], readSub: 'تقدر تغيّره بأي وقت من المساعد.',
    // 5
    liveTitle: 'الفريق يشتغل الحين', planLive: 'المخطط يتعبّى', liveNote: 'تقدر تطلع من الصفحة. نكمل ونعلمك أول ما تجهز.',
    nodes: [['قراءة الغرفة', 'جدران · باب · شباك · مكيف'], ['المنسّق يختار القطع', 'قطع مرشحة من متاجر سعودية'], ['ترتيب القطع بالمقاسات', 'هامش ٥ سم حول كل قطعة'], ['مراجعة الميزانية', 'نتأكد إنها ضمن ميزانيتك'], ['الرندر', 'صورة لغرفتك أنت']],
    stDone: 'تم', stWork: 'يشتغل…', stWait: 'ينتظر', workDone: 'خلصنا! شوف غرفتك.',
    // 6
    viewsLabel: 'طريقة العرض', views: ['3D', 'الرندر', 'المخطط'], renderAlt: 'رندر لغرفة النوم بعد التصميم', drag: 'اسحب عشان تلف',
    viewNotes: ['نموذج 3D بالمقاسات الحقيقية', 'رندر لغرفتك أنت من صورك', 'المخطط بالسنتيمتر'],
    piecesTitle: 'القطع في التصميم', swap: 'بدّل', total: 'المجموع', changeHint: 'تبي تغيّر شي؟ قل للمساعد، وما نغيّر شي قبل ما توافق.', askChange: 'اطلب تعديل',
    // 7
    atStore: 'عند المتجر ↗', share: 'شارك القائمة', pdf: 'اطبعها أو احفظها PDF', copied: 'انسخ الرابط ✓', sampleNote: 'أسعار تجريبية للتصميم فقط.', inBudget: 'ضمن ميزانيتك · باقي', overBudget: 'فوق ميزانيتك بـ',
    // rebuild
    rbTitle: 'هالتغيير بيعيد التصميم', rbBody1: 'لو عدّلت', rbBody2: 'بنعيد التصميم من جديد، والقطع والأسعار ممكن تتغير. تقدر تشوف بس بدون تعديل.',
    rbView: 'أشوف بس', rbEdit: 'عدّل وأعد التصميم', cancel: 'إلغاء', viewBanner: 'تشوف بس. أي تعديل هنا بيعيد التصميم.',
  },
  en: {
    saved: 'Saved', langBtn: 'عربي', account: 'Account', stepsLabel: 'Design steps', step: 'Step', of: 'of', back: 'Back', next: 'Continue', finish: 'Done ✓',
    labels: ['Room', 'Doors & windows', 'Questions', 'Taste', 'Team at work', 'Your room', 'Shopping'],
    titles: ['Measure your room.', 'Check the doors and windows.', 'A few quick questions.', 'Show us your taste.', 'The team is designing.', 'Your room is ready.', 'Your shopping list.'],
    subs: [
      'Sizes from your tape, a photo of each wall. We never guess a size from a photo.',
      'This is what we found in your photos. Confirm each one or move it to the right spot.',
      'So we design for you and your family, not a generic room.',
      'Pick your colours and add Pinterest images you like. We read your taste from them.',
      'The Stylist picks real pieces from Saudi stores, and the solver fits them to your sizes.',
      'See it in 3D, as a render of your own room, or as a plan.',
      'Every piece with its price and store, sizes from the catalog.',
    ],
    cm: 'cm', sar: 'SAR',
    roomType: 'Room type', types: ['Bedroom', 'Majlis', 'Living room', "Kids' room", 'Office'],
    dims: 'Sizes from your tape', dimLabels: ['Width', 'Length', 'Height'], noGuess: 'Sizes come from you. Photos only tell us where the doors and windows are.',
    photos: 'Wall photos · 2 to 4', wall: 'Wall', addPhoto: 'Add photo', removePhoto: 'Remove photo', planTitle: 'Floor plan', area: 'Area',
    dimsError: 'Enter width, length and height (100 to 2000 cm).', photosError: 'Add at least two photos.',
    wallPhoto: 'Wall photo with detected openings', door: 'Door', window: 'Window', ac: 'AC', sure: 'sure', notSure: 'not sure',
    confirm: 'Confirm', confirmed: 'Confirmed ✓', move: 'Move', addMissing: 'Missed something? Add it', openingsError: 'Confirm every door and window before you continue.',
    qWho: 'Who uses the room?', who: ['Me', 'A couple', 'Kids', 'Guests'], qBudget: 'Budget', qPriorities: 'What matters most?',
    prios: ['Storage', 'Cozy', 'Work desk', 'Lighting', 'Space'], qPrayer: 'A prayer spot', qPrayerSub: 'Facing the qibla, kept clear.',
    qChatHint: 'Rather answer by chatting? Open the assistant below.',
    palTitle: 'Colour palette', palettes: ['Warm sand', 'Calm olive', 'White & oak', 'Night blue'],
    inspTitle: 'Images you like from Pinterest', pinPh: 'Paste a Pinterest board or pin link', add: 'Add', upload: 'Upload image', remove: 'Remove image', inspAlt: 'Inspiration image',
    pinBad: 'The link must be from pinterest.com or pin.it', pinAdded: 'Link added. We read its images once the backend is connected.',
    dataNote: 'We only use these images to read your taste.', readTitle: 'What we read from your taste',
    tags: ['Warm wood', 'Calm colours', 'Minimal', 'Soft fabrics', 'Low light'], readSub: 'You can change it any time from the assistant.',
    liveTitle: 'The team is working', planLive: 'The plan fills in', liveNote: 'You can leave the page. We keep going and tell you when it is ready.',
    nodes: [['Reading the room', 'Walls · door · window · AC'], ['Stylist picks pieces', 'Candidates from Saudi stores'], ['Fitting pieces to size', '5 cm clearance around each piece'], ['Budget check', 'Making sure it fits your budget'], ['Render', 'A picture of your own room']],
    stDone: 'Done', stWork: 'Working…', stWait: 'Waiting', workDone: 'All done! See your room.',
    viewsLabel: 'View', views: ['3D', 'Render', 'Plan'], renderAlt: 'Render of the designed bedroom', drag: 'Drag to rotate',
    viewNotes: ['3D model at real sizes', 'A render of your own room from your photos', 'Plan in centimetres'],
    piecesTitle: 'Pieces in the design', swap: 'Swap', total: 'Total', changeHint: 'Want to change something? Tell the assistant. Nothing changes until you confirm.', askChange: 'Ask for a change',
    atStore: 'At the store ↗', share: 'Share the list', pdf: 'Print or save as PDF', copied: 'Link copied ✓', sampleNote: 'Sample prices, for the design only.', inBudget: 'Within your budget · left', overBudget: 'Over your budget by',
    rbTitle: 'This change rebuilds the design', rbBody1: 'If you edit', rbBody2: 'we design the room again, and pieces and prices may change. You can just look without editing.',
    rbView: 'Just look', rbEdit: 'Edit and rebuild', cancel: 'Cancel', viewBanner: 'View only. Any edit here rebuilds the design.',
  },
};

export type Copy = (typeof COPY)['ar'];
