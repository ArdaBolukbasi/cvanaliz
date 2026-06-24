from flask import Flask, render_template, request
from dotenv import load_dotenv
import os
import time

import google.generativeai as genai
import markdown



app = Flask(__name__)


BASE_DIR = os.path.abspath(os.path.dirname(__file__))
UPLOAD_FOLDER = os.path.join(BASE_DIR, 'uploads')
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['MAX_CONTENT_LENGTH'] = 10 * 1024 * 1024 # 10 MB Limit
if not os.path.exists(UPLOAD_FOLDER): os.makedirs(UPLOAD_FOLDER)
load_dotenv()
genai.configure(api_key=os.getenv("GENAI_API_KEY"))


generation_config = {

    "temperature": 0.0,

    "top_p": 1,

    "top_k": 32,

    "max_output_tokens": 4096,
}

model = genai.GenerativeModel(

    model_name="models/Gemini 3.1 Flash Lite",

    generation_config=generation_config

)



@app.route('/')

def index():

    return render_template('index.html')


@app.route('/analiz', methods=['POST'])
def analiz():
    existing_filename = request.form.get('existing_filename', '').strip()
    force_analysis = request.form.get('force_analysis') == 'true'
    
    # 1. DOSYA YÖNETİMİ
    dosya_yolu = None
    
    if 'cv_dosyasi' in request.files and request.files['cv_dosyasi'].filename != '':
        # Yeni dosya yüklendi
        dosya = request.files['cv_dosyasi']
        dosya_yolu = os.path.join(app.config['UPLOAD_FOLDER'], dosya.filename)
        dosya.save(dosya_yolu)
    elif existing_filename:
        # Eski dosya kullanılacak (Force durumunda)
        dosya_yolu = os.path.join(app.config['UPLOAD_FOLDER'], existing_filename)
        if not os.path.exists(dosya_yolu):
            return "Dosya bulunamadı, lütfen tekrar yükleyin."
    else:
        return "Dosya seçilmedi!"

    # Güvenlik için dosya adını al
    dosya_adi = os.path.basename(dosya_yolu)

    # 2. PARAMETRELERİ AL
    is_ilani = request.form.get('is_ilani', '').strip()
    ozel_mesaj = request.form.get('ozel_mesaj', '').strip()
    
    # Kullanıcı soru sormadıysa, otomatik olarak geliştirme tavsiyesi iste
    if not ozel_mesaj:
        ozel_mesaj = "CV'me ve kariyerime dayanarak kendimi nasıl daha fazla geliştirebilirim? Hangi alanlara (teknik veya soft skill) odaklanmalıyım? Detaylı tavsiyeler ver."

    ozel_rapor = request.form.get('ozel_rapor', '').strip()
    secilenler = request.form.getlist('tercihler') 

    # 3. PROMPT HAZIRLA
    intro_prompt = ""
    rubric_text = """
    🛑 KRİTİK PUANLAMA KURALLARI:
    1. Her kategori için belirtilen PUAN, o kategoriden alınabilecek EN YÜKSEK (MAKSİMUM) puandır.
    2. ASLA belirtilen maksimum puanı aşma. (Örneğin: Eğitim max 20 ise, Harvard mezunu bile olsa 20 ver, 21 veya 35 verme!).
    3. Puanları topladığında 100'ü geçmesi İMKANSIZDIR.

    --- PUANLAMA CETVELİ (RUBRIC - TOPLAM 100) ---
    DİKKAT: Her bir puanı neden verdiğini veya neden kırdığını UZUN VE DETAYLI BİR ŞEKİLDE AÇIKLA. Kısa cevaplar verme.

    1. **Tasarım, Düzen ve ATS Uyumu (MAKSİMUM 15 Puan):**
       - CV'nin temiz, okunabilir ve profesyonel olması.
       - Yazım hatası olmaması.
       - ATS sistemlerinin okuyabileceği formatta olması.
       - *Detaylı Açıklama Bekleniyor.*

    2. **Teknik Yetkinlikler ve Stack Uyumu (MAKSİMUM 30 Puan):**
       - Adayın bildiği dillerin (Python, Java vb.) iş ilanıyla veya sektörle uyumu.
       - Eğer sektörü yazılım,bişlim,teknoloji ile ilgiliyse Modern araçların (Git, Docker, SQL vb.) bilinmesi.
       - *Detaylı Açıklama Bekleniyor.*

    3. **Projeler, GitHub ve Pratik Uygulama (MAKSİMUM 35 Puan):**
       - Somut projelerin kalitesi, GitHub aktivitesi.
       - "Yaptım" diyebilmesi, sadece "biliyorum" dememesi.
       - *Detaylı Açıklama Bekleniyor.*

    4. **Eğitim, Sertifikalar ve Gelişim Azmı (MAKSİMUM 20 Puan):**  <-- DİKKAT: BURASI EN FAZLA 20 PUANDIR. ASLA 35 VERME!
       - Üniversite eğitimi(ders içerğini vermesi gerekmiyor ama okuduğu bölüm önemli) ve not ortalaması.
       - Ekstra kurslar, sertifikalar.
       - Sürekli öğrenme ve gelişim.
       - *Detaylı Açıklama Bekleniyor.*

    --- KULLANICI TERCİHLERİ VE ANALİZ FORMATI ---

    Analizini, yorumlarını ve başlıklarını KESİNLİKLE VE SADECE **TÜRKÇE** DİLİNDE YAZ. (CV İngilizce olsa bile Türkçe rapor ver).

    - **DOSYA/GÖRÜNTÜ DURUMU:** CV bir resim veya taranmış PDF ise, görüntü işleme ile içeriği okuduğunu belirt. Eğer metin HİÇ okunamıyorsa "Metin Okuma Hatası" ver.

    🛑 SON KONTROL (ÇIKTI ÜRETMEDEN ÖNCE KENDİNİ DENETLE):
    - Eğitim bölümüne 20'den fazla puan verdin mi? Evetse 20'ye düşür.
    - Proje bölümüne 35'den fazla puan verdin mi? Evetse 35'e düşür.
    - Toplam 100'ü geçiyor mu? Evetse puanları kırparak 100'e eşitle.
    """
    
    if 'ats_puani' in secilenler:
        rubric_text += """
### ATS SKORU DETAYI
Kritik Kural: Verdiğin genel X/100 puanı, aşağıdaki 4 alt puanın TOPLAMINA tam olarak eşit olmalıdır.
(Puan 1) + (Puan 2) + (Puan 3) + (Puan 4) = GENEL SKOR.
Lütfen toplamayı iki kez kontrol et.
1. **Tasarım, Düzen ve ATS Uyumu:** (X/15 Puan) - Açıklama
2. **Teknik Yetkinlikler ve Stack Uyumu:** (X/30 Puan) - Açıklama
3. **Projeler, GitHub ve Pratik Uygulama:** (X/35 Puan) - Açıklama
4. **Eğitim, Sertifikalar ve Gelişim Azmi:** (X/20 Puan) - Açıklama
"""
    if 'guclu_yonler' in secilenler:
        rubric_text += "\n\n### 💪 GÜÇLÜ YÖNLER\nAdayı öne çıkaran en net 8 özellik.\n⚠️ ZORUNLU FORMAT:\n- 🚀 Madde 1...\n- 💻 Madde 2...\n(Her madde YENİ SATIRDA ve '-' ile başlamalıdır. Asla paragraf olarak yazma.)"
    if 'gelistirme' in secilenler:
        rubric_text += "\n\n### 🚨 GELİŞTİRİLMESİ GEREKENLER\nKritik hatalar ve eksikler.\n⚠️ ZORUNLU FORMAT:\n- ⚠️ Hata 1...\n- 📝 Eksik 2...\n(Her madde YENİ SATIRDA ve '-' ile başlamalıdır. Asla paragraf olarak yazma.)"
    if 'eksik_kelimeler' in secilenler:
        rubric_text += "\n\n### 🔑 EKSİK ANAHTAR KELİMELER\nSektör standardı olup CV'de bulunmayan terimler.\n⚠️ ZORUNLU FORMAT:\n- 🔑 Kelime 1...\n- 🔑 Kelime 2...\n(Her madde YENİ SATIRDA ve '-' ile başlamalıdır. Asla paragraf olarak yazma.)"
    if 'mulakat_sorulari' in secilenler:
        rubric_text += "\n\n### ❓ MÜLAKAT SORULARI\nBu adayı zorlayacak 2 teknik soru (Her sorunun **BAŞINA** düşündürücü bir emoji ekle)."
    
    if ozel_rapor:
        rubric_text += f"\n\n### ÖZEL RAPOR\n{ozel_rapor}"


    if is_ilani:
        rubric_text += "\n\n--- REFERANS İŞ İLANI Reference ---\n"
        rubric_text += str(is_ilani)
        rubric_text += "\n--- END ---\n"
        
        rubric_text += """
### 🎯 İŞ İLANI UYUM ANALİZİ
Verilen iş ilanına göre adayın bu işe kabul edilme ihtimalini (Yüksek/Orta/Düşük) değerlendir.
1. **İşe Alım İhtimali:** (örn: %75 - Yüksek)
2. **Aksiyon Planı:** Bu işi almak için adayın yapması gereken 3 somut şey.
"""

    # SOHBET KISMINI ENGELLEME VE FORMAT ZORLAMASI
    rubric_text += "\n\n🚀 ÖNEMLİ: Çıktı üretirken 'Tamam, analiz ediyorum', 'İşte raporunuz' gibi GİRİŞ CÜMLELERİ KESİNLİKLE KURMA. Sadece yukarıdaki başlıkları (###) kullanarak direkt rapora başla."
    
    # INTRO PROMPT BELİRLEME
    if ozel_mesaj:
        # 1. KULLANICI SORUSU (EN YÜKSEK ÖNCELİK - EN SONDA CEVAPLA)
        intro_prompt = f"""
        🛑 GÖREV DEĞİŞİKLİĞİ: KULLANICI SORUSU VE CV ANALİZİ
        Kullanıcı bu belge hakkında özel bir soru sordu.
        
        KULLANICI SORUSU: "{ozel_mesaj}"
        
        GÖREVLERİN (SIRASIYLA):
        1. ÖNCELİKLE belgeyi bir CV olarak varsay ve aşağıdaki PUANLAMA CETVELİNE göre tam analiz yap (Puanlar, Güçlü Yönler vs.).
        2. Analizin EN SONUNA, "### 💬 KULLANICININ SORUSUNA CEVAP" başlığı aç ve soruyu detaylıca yanıtla.
        3. Cevabı KESİNLİKLE **TÜRKÇE** ver.
        
        ASLA "Bu bir CV değil" diyerek reddetme. Her durumda analiz üret.
        GİRİŞ CÜMLESİ KURMA (Tamam, anladım vs. DEME). Direkt BAŞLIKLARLA rapora başla.
        """
    elif force_analysis or is_ilani:
        # 2. ZORLA MODU (VEYA İŞ İLANI VARSA)
        intro_prompt = f"""
        🛑 DİKKAT: KULLANICI BU DOSYANIN BİR CV OLDUĞUNU ONAYLADI.
        SANA GÖRE CV'YE BENZEMESE BİLE (Resim, Yemek Tarifi vs.) KESİNLİKLE REDDETME.
        
        GÖREVİN:
        Bu belgedeki metinleri bir CV gibi yorumla ve aşağıdaki puanlama sistemine göre analiz et.
        ASLA HATA MESAJI DÖNME.
        GİRİŞ CÜMLESİ KURMA (Tamam, anladım vs. DEME). Direkt BAŞLIKLARLA rapora başla.
        """
    else:
        # 3. NORMAL MOD
        intro_prompt = f"""
        🛑 GÖREV: BELGE ANALİZİ (ESNEK MOD)
        Yüklenen dosyayı bir CV (Özgeçmiş) olarak analiz et.
        
        ⚠️ KRİTİK KURAL:
        Yüklenen dosya "Standart Bir CV" gibi görünmeyebilir. Şunlar KESİNLİKLE KABUL EDİLMELİDİR:
        - Web sitesi ekran görüntüleri (LinkedIn, Github, Portfolyo vb.) -> BUNLAR GEÇERLİDİR.
        - Telefondan çekilmiş fotoğraflar.
        - Düz yazı formatındaki kariyer özetleri.
        
        🔴 SADECE VE SADECE ŞUNLARI REDDET (BLACKLIST):
        1. Fatura / Fiş / Makbuz
        2. Yemek Tarifi
        3. Alakasız Doğa/Manzara Fotoğrafı
        4. Sadece satır satır kod içeren dosyalar (İçinde açıklama yoksa)
        5. Ders notları
        6. Okul notları
        
        EĞER DOSYA YUKARIDAKİ "BLACKLIST" LİSTESİNDE DEĞİLSE:
        - Dosyayı CV olarak kabul et.
        - "Bu bir web sayfası" veya "Bu bir ekran görüntüsü" gibi uyarılar VERME.
        - İçindeki metinleri kariyer geçmişi olarak yorumla ve analize başla.
        
        EĞER DOSYA "BLACKLIST" İÇİNDEYSE (GERÇEKTEN ALAKASIZSA):
        Aşağıdaki hatayı yaz ve bitir:
        "# ⚠️ Belge Hatası"
        "Yüklenen dosya bir CV olarak algılanamadı."
        "**Algılanan Tür:** [Tür Bilgisi]"
        """

    # Son Prompt Birleştirme
    # Son Prompt Birleştirme (F-string kullanmadan birleştiriyoruz, çünkü içerikte { } olabilir)
    prompt = intro_prompt + "\n\n" + rubric_text

    try:
        # MIME TYPE TESPİTİ ve YÜKLEME
        import mimetypes
        mime_type, _ = mimetypes.guess_type(dosya_yolu)
        if not mime_type:
            mime_type = "application/pdf"

        yuklenen_dosya = genai.upload_file(dosya_yolu, mime_type=mime_type)
        time.sleep(2)
        response = model.generate_content([yuklenen_dosya, prompt])

        html_icerik = markdown.markdown(response.text)
        
        # Eğer analiz başarılıysa (ATS Detayı varsa) ama içinde hata mesajı kalmışsa temizle
        if "ATS SKORU DETAYI" in response.text or "GÜÇLÜ YÖNLER" in response.text:
            html_icerik = html_icerik.replace("⚠️ Belge Hatası", "").replace("# ⚠️ Belge Hatası", "")
            # Hata mesajının devamını temizlemek için regex veya split kullanılabilir ama basitçe bilinen kalıpları silelim
            html_icerik = html_icerik.replace('Yüklenen dosya bir CV (Özgeçmiş) olarak algılanamadı.', '')
            html_icerik = html_icerik.replace('Lütfen geçerli bir özgeçmiş dosyası yükleyiniz.', '')
        
        # HATA KONTROLÜ (FORCE DEĞİLSE VE ÖZEL DURUM YOKSA)
        # HATA KONTROLÜ (FORCE DEĞİLSE VE ÖZEL DURUM YOKSA)
        if not force_analysis and not ozel_mesaj and not is_ilani and ("⚠️ Belge Hatası" in response.text or "Belge Tanınamadı" in response.text) and "ATS SKORU DETAYI" not in response.text and "GÜÇLÜ YÖNLER" not in response.text:
            # HTML Hazırlığı (Concatenation ile güvenli CSS)
            head_html = """
            <!DOCTYPE html>
            <html lang="tr">
            <head>
                <meta charset="UTF-8">
                <meta name="viewport" content="width=device-width, initial-scale=1.0">
                <title>Belge Tipi Uyarısı</title>
                <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700&display=swap" rel="stylesheet">
                <style>
                    body {{ font-family: 'Inter', sans-serif; background: #0F0A1F; color: white; display: flex; justify-content: center; align-items: center; height: 100vh; margin: 0; }}
                    .container {{ background: rgba(255, 255, 255, 0.05); padding: 40px; border-radius: 20px; text-align: center; max-width: 500px; border: 1px solid rgba(139, 92, 246, 0.3); }}
                    h1 {{ color: #EF4444; margin-bottom: 20px; }}
                    p {{ color: #D1D5DB; margin-bottom: 30px; line-height: 1.6; }}
                    .btn {{ display: inline-block; padding: 12px 24px; border-radius: 12px; font-weight: 600; text-decoration: none; transition: all 0.3s; cursor: pointer; border: none; font-size: 16px; margin: 5px; }}
                    .btn-primary {{ background: #8B5CF6; color: white; }}
                    .btn-primary:hover {{ background: #7C3AED; transform: translateY(-2px); }}
                    .btn-secondary {{ background: transparent; border: 1px solid #6B7280; color: #D1D5DB; }}
                    .btn-secondary:hover {{ background: rgba(255, 255, 255, 0.1); }}
                    .hidden {{ display: none; }}

                    /* Loading Overlay */
                    #loadingOverlay {{
                        position: fixed;
                        top: 0;
                        left: 0;
                        width: 100%;
                        height: 100%;
                        background: rgba(15, 10, 31, 0.9);
                        display: flex;
                        justify-content: center;
                        align-items: center;
                        flex-direction: column;
                        z-index: 9999;
                        opacity: 0;
                        pointer-events: none;
                        transition: opacity 0.3s ease;
                    }}
                    #loadingOverlay.active {{
                        opacity: 1;
                        pointer-events: all;
                    }}
                    .spinner {{
                        width: 50px;
                        height: 50px;
                        border: 3px solid rgba(139, 92, 246, 0.3);
                        border-radius: 50%;
                        border-top-color: #8B5CF6;
                        animation: spin 1s ease-in-out infinite;
                        margin-bottom: 15px;
                    }}
                    @keyframes spin {{
                        to {{ transform: rotate(360deg); }}
                    }}
                </style>
            </head>
            <body>
                <!-- Loading Overlay -->
                <div id="loadingOverlay">
                    <div class="spinner"></div>
                    <div style="color: #A78BFA; font-weight: 500;">CV Analiz Ediliyor...</div>
                </div>

                <div class="container">
                    <div style="font-size: 48px; margin-bottom: 20px;">🤔</div>
                    <h1>Bu Bir CV mi?</h1>
                    <p>
                        Yapay zeka bu belgenin bir Özgeçmiş (CV) olmadığından şüpheleniyor.<br>
                        <strong>Analiz Sonucu:</strong> """ + html_icerik + """
                    </p>
                    
                    <form id="forceForm" action="/analiz" method="POST">
                        <input type="hidden" name="existing_filename" value=\"""" + dosya_adi + """\">
                        <input type="hidden" name="force_analysis" value="true">
                        <input type="hidden" name="is_ilani" value=\"""" + str(is_ilani) + """\">
                        <input type="hidden" name="ozel_rapor" value=\"""" + str(ozel_rapor) + """\">
                        <input type="hidden" name="ozel_mesaj" value=\"""" + str(ozel_mesaj) + """\">
                        """ + ''.join([f'<input type="hidden" name="tercihler" value="{x}">' for x in secilenler]) + """
                        
                        <button type="submit" class="btn btn-primary">Evet, Bu Bir CV (Zorla Analiz Et)</button>
                        <a href="/" class="btn btn-secondary">Hayır, Geri Dön</a>
                    </form>
                </div>

                <script>
                    document.getElementById('forceForm').addEventListener('submit', function() {{
                        document.getElementById('loadingOverlay').classList.add('active');
                    }});
                </script>
            </body>
            </html>
            """
            return head_html
       
        return f"""
        <!DOCTYPE html>
        <html lang="tr">
        <head>
            <meta charset="UTF-8">
            <meta name="viewport" content="width=device-width, initial-scale=1.0">
            <title>CV Analiz Raporu - AI Kariyer Asistanı</title>
            <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&display=swap" rel="stylesheet">
            <style>
                :root {{
                    --primary-purple: #8B5CF6;
                    --secondary-purple: #A855F7;
                    --dark-purple: #6D28D9;
                    --light-purple: #C4B5FD;
                    --bg-dark: #0F0A1F;
                    --bg-card: rgba(15, 10, 31, 0.8);
                    --text-primary: #FFFFFF;
                    --text-secondary: #A78BFA;
                    --text-muted: #9CA3AF;
                    --success-green: #10B981;
                    --warning-yellow: #F59E0B;
                    --danger-red: #EF4444;
                }}

                * {{
                    margin: 0;
                    padding: 0;
                    box-sizing: border-box;
                }}

                body {{
                    font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
                    background: var(--bg-dark);
                    min-height: 100vh;
                    overflow-x: hidden;
                    position: relative;
                }}

                /* Animated Background */
                .bg-gradient {{
                    position: fixed;
                    top: 0;
                    left: 0;
                    width: 100%;
                    height: 100%;
                    background: 
                        radial-gradient(ellipse at 20% 20%, rgba(139, 92, 246, 0.15) 0%, transparent 50%),
                        radial-gradient(ellipse at 80% 80%, rgba(168, 85, 247, 0.15) 0%, transparent 50%);
                    z-index: 0;
                }}

                .orb {{
                    position: fixed;
                    border-radius: 50%;
                    filter: blur(80px);
                    opacity: 0.5;
                    animation: float 20s ease-in-out infinite;
                    z-index: 0;
                }}

                .orb-1 {{
                    width: 500px;
                    height: 500px;
                    background: linear-gradient(135deg, var(--primary-purple) 0%, var(--dark-purple) 100%);
                    top: -150px;
                    left: -150px;
                }}

                .orb-2 {{
                    width: 400px;
                    height: 400px;
                    background: linear-gradient(135deg, var(--secondary-purple) 0%, #7C3AED 100%);
                    bottom: -100px;
                    right: -100px;
                    animation-delay: -7s;
                }}

                @keyframes float {{
                    0%, 100% {{ transform: translate(0, 0) scale(1); }}
                    50% {{ transform: translate(-20px, 20px) scale(1.05); }}
                }}

                .main-wrapper {{
                    position: relative;
                    z-index: 10;
                    max-width: 1400px;
                    margin: 0 auto;
                    padding: 40px 24px;
                }}

                /* Score Card */
                .score-card {{
                    background: var(--bg-card);
                    backdrop-filter: blur(40px);
                    border: 1px solid rgba(139, 92, 246, 0.3);
                    border-radius: 32px;
                    padding: 48px;
                    text-align: center;
                    margin-bottom: 32px;
                    position: relative;
                    overflow: hidden;
                    animation: cardAppear 0.8s cubic-bezier(0.16, 1, 0.3, 1) forwards;
                }}

                .score-card::before {{
                    content: '';
                    position: absolute;
                    top: -2px;
                    left: -2px;
                    right: -2px;
                    bottom: -2px;
                    background: linear-gradient(135deg, var(--primary-purple), var(--secondary-purple));
                    border-radius: 34px;
                    z-index: -1;
                    opacity: 0.5;
                    animation: borderGlow 6s ease infinite;
                }}

                @keyframes borderGlow {{
                    0%, 100% {{ opacity: 0.5; }}
                    50% {{ opacity: 0.8; }}
                }}

                @keyframes cardAppear {{
                    from {{
                        opacity: 0;
                        transform: translateY(30px);
                    }}
                    to {{
                        opacity: 1;
                        transform: translateY(0);
                    }}
                }}

                .score-title {{
                    font-size: 24px;
                    font-weight: 700;
                    color: var(--text-primary);
                    margin-bottom: 32px;
                    background: linear-gradient(135deg, #FFFFFF 0%, var(--light-purple) 100%);
                    -webkit-background-clip: text;
                    -webkit-text-fill-color: transparent;
                }}

                /* Circular Score */
                .score-circle-container {{
                    display: inline-block;
                    position: relative;
                    margin: 20px 0 32px;
                }}

                .score-circle {{
                    width: 240px;
                    height: 240px;
                    border-radius: 50%;
                    background: conic-gradient(
                        var(--primary-purple) 0deg,
                        var(--secondary-purple) calc(var(--score) * 3.6deg),
                        rgba(139, 92, 246, 0.1) calc(var(--score) * 3.6deg)
                    );
                    display: flex;
                    align-items: center;
                    justify-content: center;
                    animation: rotateIn 1.5s cubic-bezier(0.16, 1, 0.3, 1) forwards;
                    box-shadow: 0 0 60px rgba(139, 92, 246, 0.5);
                }}

                @keyframes rotateIn {{
                    from {{
                        transform: rotate(-90deg) scale(0.8);
                        opacity: 0;
                    }}
                    to {{
                        transform: rotate(0deg) scale(1);
                        opacity: 1;
                    }}
                }}

                .score-circle::before {{
                    content: '';
                    width: 200px;
                    height: 200px;
                    background: var(--bg-dark);
                    border-radius: 50%;
                    position: absolute;
                }}

                .score-value {{
                    position: relative;
                    z-index: 1;
                    display: flex;
                    flex-direction: column;
                    align-items: center;
                }}

                .score-number {{
                    font-size: 72px;
                    font-weight: 900;
                    background: linear-gradient(135deg, var(--primary-purple), var(--secondary-purple));
                    -webkit-background-clip: text;
                    -webkit-text-fill-color: transparent;
                    line-height: 1;
                }}

                .score-max {{
                    font-size: 24px;
                    color: var(--text-muted);
                    font-weight: 600;
                    margin-top: 8px;
                }}

                .score-label {{
                    font-size: 16px;
                    color: var(--text-secondary);
                    font-weight: 600;
                    text-transform: uppercase;
                    letter-spacing: 2px;
                    margin-top: 12px;
                }}

                /* Report Container */
                .report-container {{
                    display: grid;
                    grid-template-columns: 1fr;
                    gap: 24px;
                }}

                .report-section {{
                    background: var(--bg-card);
                    backdrop-filter: blur(40px);
                    border: 1px solid rgba(139, 92, 246, 0.3);
                    border-radius: 24px;
                    padding: 40px;
                    animation: cardAppear 0.8s cubic-bezier(0.16, 1, 0.3, 1) forwards;
                    animation-delay: calc(var(--delay) * 0.1s);
                    opacity: 0;
                }}

                .report-section h1 {{
                    font-size: 32px;
                    font-weight: 800;
                    background: linear-gradient(135deg, #FFFFFF 0%, var(--light-purple) 100%);
                    -webkit-background-clip: text;
                    -webkit-text-fill-color: transparent;
                    margin-bottom: 24px;
                }}

                .report-section h2 {{
                    font-size: 24px;
                    font-weight: 700;
                    color: var(--text-primary);
                    margin-top: 32px;
                    margin-bottom: 16px;
                    padding-left: 16px;
                    border-left: 4px solid var(--primary-purple);
                }}

                .report-section h3 {{
                    font-size: 20px;
                    font-weight: 600;
                    color: var(--text-secondary);
                    margin-top: 24px;
                    margin-bottom: 12px;
                }}

                .report-section p {{
                    color: var(--text-muted);
                    font-size: 16px;
                    line-height: 1.8;
                    margin-bottom: 16px;
                }}

                .report-section ul,
                .report-section ol {{
                    margin-left: 24px;
                    margin-bottom: 20px;
                    color: var(--text-muted);
                }}

                .report-section li {{
                    margin-bottom: 12px;
                    font-size: 15px;
                    line-height: 1.7;
                }}

                .report-section strong {{
                    color: var(--text-primary);
                    font-weight: 700;
                }}

                .report-section em {{
                    color: var(--secondary-purple);
                    font-style: normal;
                    font-weight: 600;
                }}

                .report-section code {{
                    background: rgba(139, 92, 246, 0.1);
                    padding: 3px 8px;
                    border-radius: 6px;
                    font-size: 14px;
                    color: var(--light-purple);
                    font-family: 'Courier New', monospace;
                    border: 1px solid rgba(139, 92, 246, 0.2);
                }}

                /* Custom Styled Boxes */
                .strengths-box {{
                    background: rgba(16, 185, 129, 0.1) !important;
                    border-left: 4px solid var(--success-green) !important;
                    padding: 20px !important;
                    border-radius: 12px;
                    margin: 20px 0;
                }}
                .strengths-box h3 {{
                    color: var(--success-green) !important;
                    margin-top: 0 !important;
                }}
                .strengths-box ul li {{
                    color: #D1FAE5 !important;
                }}

                .weaknesses-box {{
                    background: rgba(239, 68, 68, 0.1) !important;
                    border-left: 4px solid var(--danger-red) !important;
                    padding: 20px !important;
                    border-radius: 12px;
                    margin: 20px 0;
                }}
                .weaknesses-box h3 {{
                    color: var(--danger-red) !important;
                    margin-top: 0 !important;
                }}
                .weaknesses-box ul li {{
                    color: #FEE2E2 !important;
                }}

                .report-section blockquote {{
                    background: linear-gradient(135deg, rgba(245, 158, 11, 0.1) 0%, rgba(217, 119, 6, 0.05) 100%);
                    border-left: 4px solid var(--warning-yellow);
                    padding: 20px 24px;
                    margin: 24px 0;
                    border-radius: 12px;
                    color: #FCD34D;
                }}

                /* NEW: Keywords Box (Yellow) */
                .keywords-box {{
                    background: rgba(245, 158, 11, 0.1) !important;
                    border-left: 4px solid var(--warning-yellow) !important;
                    padding: 20px !important;
                    border-radius: 12px;
                    margin: 20px 0;
                }}
                .keywords-box h3 {{
                    color: var(--warning-yellow) !important;
                    margin-top: 0 !important;
                }}
                .keywords-box ul li {{
                    color: #FDE68A !important;
                }}

                /* NEW: Questions Box (Blue) */
                .questions-box {{
                    background: rgba(59, 130, 246, 0.1) !important;
                    border-left: 4px solid #3B82F6 !important;
                    padding: 20px !important;
                    border-radius: 12px;
                    margin: 20px 0;
                }}
                .questions-box h3 {{
                    color: #3B82F6 !important;
                    margin-top: 0 !important;
                }}
                .questions-box ul li, .questions-box p {{
                    color: #BFDBFE !important;
                }}

                /* NEW: ATS Box (Purple) */
                .ats-box {{
                    background: rgba(139, 92, 246, 0.1) !important;
                    border-left: 4px solid var(--primary-purple) !important;
                    padding: 20px !important;
                    border-radius: 12px;
                    margin: 20px 0;
                }}
                .ats-box h3 {{
                    color: var(--primary-purple) !important;
                    margin-top: 0 !important;
                }}
                .ats-box ul li, .ats-box p {{
                    color: #E9D5FF !important;
                }}

                /* Action Buttons */
                .btn-container {{
                    text-align: center;
                    margin-top: 48px;
                    padding-top: 32px;
                    border-top: 1px solid rgba(139, 92, 246, 0.2);
                }}

                .btn-home {{
                    display: inline-flex;
                    align-items: center;
                    gap: 12px;
                    background: linear-gradient(135deg, var(--primary-purple) 0%, var(--secondary-purple) 100%);
                    color: white;
                    padding: 18px 40px;
                    text-decoration: none;
                    border-radius: 16px;
                    font-weight: 700;
                    font-size: 18px;
                    box-shadow: 0 8px 32px rgba(139, 92, 246, 0.4);
                    transition: all 0.4s cubic-bezier(0.16, 1, 0.3, 1);
                    text-transform: uppercase;
                    letter-spacing: 1px;
                }}

                .btn-home:hover {{
                    transform: translateY(-4px);
                    box-shadow: 0 16px 48px rgba(139, 92, 246, 0.6);
                }}

                /* Mobile Optimization */
                @media (max-width: 768px) {{
                    .main-wrapper {{
                        padding: 20px 16px;
                    }}

                    .score-card {{
                        padding: 32px 24px;
                    }}

                    .score-circle {{
                        width: 180px;
                        height: 180px;
                    }}

                    .score-circle::before {{
                        width: 150px;
                        height: 150px;
                    }}

                    .score-number {{
                        font-size: 56px;
                    }}

                    .score-max {{
                        font-size: 20px;
                    }}

                    .report-section {{
                        padding: 28px 20px;
                    }}

                    .report-section h1 {{
                        font-size: 24px;
                    }}

                    .report-section h2 {{
                        font-size: 20px;
                    }}

                    .report-section h3 {{
                        font-size: 18px;
                    }}

                    .btn-home {{
                        width: 100%;
                        justify-content: center;
                        padding: 16px 24px;
                        font-size: 16px;
                    }}
                }}
            </style>
        </head>
        <body>
            <!-- Background Effects -->
            <div class="bg-gradient"></div>
            <div class="orb orb-1"></div>
            <div class="orb orb-2"></div>

            <div class="main-wrapper">
                <!-- Score Card -->
                <div class="score-card">
                    <h2 class="score-title">🎯 Genel ATS Skoru</h2>
                    <div class="score-circle-container">
                        <div class="score-circle" id="scoreCircle" style="--score: 0">
                            <div class="score-value">
                                <div class="score-number" id="scoreNumber">0</div>
                                <div class="score-max">/100</div>
                            </div>
                        </div>
                    </div>
                    <div class="score-label">ATS Uyumluluk Puanı</div>
                </div>

                <!-- Report Content -->
                <div class="report-container">
                    <div class="report-section" style="--delay: 1">
                        {html_icerik}
                    </div>
                </div>

                <div class="btn-container">
                    <a href='/' class="btn-home">
                        <span>🏠</span>
                        <span>Yeni Analiz Yap</span>
                    </a>
                </div>
            </div>

            <script>
                // Extract ATS Score from content
                function extractScore() {{
                    const content = document.querySelector('.report-section').textContent;
                    
                    // Try to find score patterns
                    const patterns = [
                        /(\d+)\/100/,
                        /[Ss]core:\s*(\d+)/,
                        /[Pp]uan:\s*(\d+)/,
                        /[Ss]kor:\s*(\d+)/,
                        /ATS.*?(\d+)/
                    ];

                    for (let pattern of patterns) {{
                        const match = content.match(pattern);
                        if (match && match[1]) {{
                            return parseInt(match[1]);
                        }}
                    }}

                    return 0;
                }}

                // Animate score counter
                function animateScore(targetScore) {{
                    const scoreElement = document.getElementById('scoreNumber');
                    const circleElement = document.getElementById('scoreCircle');
                    let currentScore = 0;
                    const duration = 2000;
                    const startTime = Date.now();

                    function updateScore() {{
                        const elapsed = Date.now() - startTime;
                        const progress = Math.min(elapsed / duration, 1);
                        
                        const easeOutCubic = 1 - Math.pow(1 - progress, 3);
                        currentScore = Math.floor(easeOutCubic * targetScore);
                        
                        scoreElement.textContent = currentScore;
                        circleElement.style.setProperty('--score', currentScore);

                        if (progress < 1) {{
                            requestAnimationFrame(updateScore);
                        }} else {{
                            scoreElement.textContent = targetScore;
                            circleElement.style.setProperty('--score', targetScore);
                        }}
                    }}

                    requestAnimationFrame(updateScore);
                }}

                // Initialize on page load
                window.addEventListener('load', () => {{
                    setTimeout(() => {{
                        const score = extractScore();
                        animateScore(score);
                        
                        // Style Strengths, Weaknesses, Keywords, Questions, ATS
                        const sections = document.querySelectorAll('.report-section');
                        sections.forEach(section => {{
                            const headers = section.querySelectorAll('h3');
                            headers.forEach(h3 => {{
                                const text = h3.textContent.trim().toUpperCase();
                                let wrapperClass = '';

                                if (text.includes('GÜÇLÜ YÖNLER')) {{
                                    wrapperClass = 'strengths-box';
                                }} else if (text.includes('GELİŞTİRİLMESİ GEREKENLER')) {{
                                    wrapperClass = 'weaknesses-box';
                                }} else if (text.includes('EKSİK ANAHTAR KELİMELER')) {{
                                    wrapperClass = 'keywords-box';
                                }} else if (text.includes('MÜLAKAT SORULARI')) {{
                                    wrapperClass = 'questions-box';
                                }} else if (text.includes('ATS SKORU')) {{
                                    wrapperClass = 'ats-box';
                                }}

                                if (wrapperClass) {{
                                    const wrapper = document.createElement('div');
                                    wrapper.className = wrapperClass;
                                    
                                    h3.parentNode.insertBefore(wrapper, h3);
                                    wrapper.appendChild(h3);
                                    
                                    let nextEl = wrapper.nextElementSibling;
                                    // Move following P, UL, BLOCKQUOTE elements into wrapper
                                    while (nextEl && (nextEl.tagName === 'P' || nextEl.tagName === 'UL' || nextEl.tagName === 'OL' || nextEl.tagName === 'BLOCKQUOTE')) {{
                                        const toMove = nextEl;
                                        nextEl = nextEl.nextElementSibling;
                                        wrapper.appendChild(toMove);
                                    }}
                                }}
                            }});
                        }});
                        
                    }}, 500);
                }});
            </script>
        </body>
        </html>
        """

    except Exception as e:
        error_msg = str(e)
        friendly_error = ""
        
        if "400" in error_msg and "32 images" in error_msg:
            friendly_error = """
            <h2 style="color: #dc2626; margin-bottom: 20px;">⚠️ Belge Çok Uzun / Sayfa Sınırı Aşıldı</h2>
            <p>Yüklediğiniz CV dosyası çok fazla sayfa veya görsel içeriyor (Maksimum sınır aşıldı).</p>
            <p><strong>Neden bu hatayı alıyorum?</strong></p>
            <ul>
                <li>Yapay zeka modeli bir seferde en fazla 32 sayfa/resim işleyebilir.</li>
                <li>Yüklediğiniz PDF çok uzun olabilir.</li>
            </ul>
            <p style="margin-top: 20px;"><strong>Çözüm Önerisi:</strong> Lütfen daha kısa (özetli) bir versiyonunu veya sayfa sayısı azaltılmış bir PDF yükleyiniz.</p>
            """
        else:
            friendly_error = f"""
            <h2 style="color: #dc2626; margin-bottom: 20px;">⚠️ Beklenmeyen Bir Hata Oluştu</h2>
            <p>Analiz sırasında teknik bir sorun meydana geldi.</p>
            <p style="background: #f3f4f6; padding: 15px; border-radius: 8px; font-family: monospace; color: #b91c1c;">{error_msg}</p>
            """

        html_head = """
        <!DOCTYPE html>
        <html lang="tr">
        <head>
            <meta charset="UTF-8">
            <meta name="viewport" content="width=device-width, initial-scale=1.0">
            <title>Hata - AI Kariyer Asistanı</title>
            <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
            <style>
                body {
                    font-family: 'Inter', sans-serif;
                    background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
                    min-height: 100vh;
                    display: flex;
                    justify-content: center;
                    align-items: center;
                    padding: 20px;
                    margin: 0;
                }
                .error-container {
                    background: white;
                    padding: 40px;
                    border-radius: 20px;
                    max-width: 600px;
                    width: 100%;
                    box-shadow: 0 20px 60px rgba(0,0,0,0.3);
                    text-align: center;
                }
                .btn-home {
                    display: inline-block;
                    background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
                    color: white;
                    padding: 12px 30px;
                    text-decoration: none;
                    border-radius: 12px;
                    font-weight: 600;
                    margin-top: 25px;
                    transition: transform 0.2s;
                }
                .btn-home:hover {
                    transform: translateY(-2px);
                }
                ul {
                    text-align: left;
                    margin-top: 15px;
                    color: #4b5563;
                }
                li { margin-bottom: 8px; }
            </style>
        </head>
        <body>
            <div class="error-container">
                <div style="font-size: 50px; margin-bottom: 20px;">🤖💥</div>
        """
        
        html_end = """
                <a href='/' class="btn-home">🏠 Ana Sayfaya Dön</a>
            </div>
        </body>
        </html>
        """
        
        return html_head + friendly_error + html_end



if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)