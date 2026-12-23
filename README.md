# BlendAvP - Blender RIF Exporter

---
## Słowem Wstępu

Niniejszy projekt ma na celu zaoferowanie zmodernizowanych narzędzi modderskich dla gry Aliens vs Predator (1999/Classic). Rozwijany jest on jako pełnoprawny extension dla edytora Blender i jest w miarę możliwości niezależny - większość operacji, które można było robić na grze za pomocą oficjalnych modding tools, powinno się teraz dać wykonać z pomocą tego extension. 

Extension jest wygenerowany przez agenta AI pod moim czujnym okiem. Nie jest to "one-shooted slop" - każdy etap rozwojowy jest przeze mnie moderowany, a zmiany ręcznie testowane. Sam projekt jest na tyle złożony, że w trakcie prac, agent wielokrotnie uderzał o ścianę i bez mojego naprowadzania nie dałby rady posunąć go do przodu. Wystarczy wspomnieć, że doprowadzenie projektu do stanu używalności pierwszej wersji 1.0.0 zajęło miesiąc czasu i kosztowało prawie 5mln tokenów. 
Oprócz tego, cały ogólny UI design wtyczki został opracowany przezmnie, bez użycia bota. To samo się tyczy dokumentacji - nawet najlepsze narzędzie nie obroni się jeżeli zabraknie dobrej instrukcji użytkowania i dlatego napisałem ją ręcznie. 

Niemniej - jakieś błędy na pewno się zdarzą i jeżeli na jakieś traficie (albo macie sugestie dotyczące usprawnień), to dajcie znać na git issues i/lub na "dyskusjach" projektu - zobaczę co się da zrobić :)

Adi

---
## Pobieranie

RIF Eksporter - jest przeze mnie hostowany na GitHubie - i jego polecam jako najnowsze źródło gotowych do instalacji realeses. Oprócz tego rozszerzenie uploaduję na łamach serwisu IndieDB/Moddb - te jednak nie mają każdej wersji i generalnie są odrobinę do tyłu z realeasami.
Będę się też starał dodawać projekt na oficjalny hosting extensions blendera - ale jako, że ten jest ręcznie moderowany, to on może laggować najbardziej za pozostałymi źródłami.

* GitHub: https://github.com/AdiJager/BlendAvP
* ModDB: https://www.moddb.com/mods/blendavp-blender-rif-exporter
* Blender Extensions: *Coming Soon*

---
## Wymagania

Oryginalna wersja rozszerzenia była rozwijana na blenderze 5.2, ale powinna ono działać na każdej wersji edytora począwszy od wersji 4.4.
Oprócz tego (oczywiście) jest potrzebna sama gra, gdyż rozszerzenie sięga do jej zasobów. BlendAvP był testowany z wersją "classsic" steam, ale inne edycje gry również powinny działać.

Opcjonalnie: warto mieć w folderze instalacji gry s**hape_rifs** z oficjalnej paczki narzędzi modderskich, co pozwoli rozszerzeniu zaimportować modele używane w grze do sceny blendera. Nie jest to wymagane, ale mocno ułatwia pracę. W przeciwnym razie wszystkie obiekty poziomów będzie trzeba modelować ręcznie. Więcej o tym w sekcji "konfiguracja".

---
## Instalacja

Instalacja jest banalnie prosta i nie odbiega niczym od innych rozszerzeń blendera. Po zapisaniu archiwum .zip na dysku (w dowolnym folderze), wystarczy otworzyć blendera i wejść do jego ustawień przez: **Edit => Preferences...**
W nowo otwartym oknie przejdź na zakładkę **"Get Extensions..."** i w niej rozwiń "strzałkę" obok pola **"Repositories"**. Z rozwiniętego menu wybierz: "Install from Disc...", wskaż pobranego zip... i wiola - to wszystko :)
Jeżeli instalacja przebiegła pomyślnie to pod menu:  **"Add"** (w object mode) powinieneś zobaczyć całą nową pozycję nazwaną po prostu **"AvP"**, a pod menu **"Export"** powinien być widoczny format **.RIF**

![](../img/export.png)

---
## Konfiguracja

Po instalacji, rozszerzenie **Aliens vs Predator RIF Exporter** pojawi się na liście extensions. Aby jednak z niego w pełni korzystać należy jeszcze zrobić parę dodatkowych kroków. 
W pozycji rozszerzenia, rozwiń listę "Details":

![](../img/view_details.png)

Co pokaże opcje, które są potrzebne do konfiguracji:

![](../img/ext_settings.png)

Najważniejszym krokiem jest wskazanie instalacji gry w polu: **"Game Directory".**. To według tej ścieżki extension wyszukuje zasoby niezbędne do budowania poziomów gry.

Po zrobieniu tego kliknij **"Load Game Textures"**, co załaduje wszystkie tekstury gry do pliku .blend. Zapewne będziesz chciał z nich korzystać przy konstruowaniu swojego poziomu gry :)

**Uwaga: Uruchomienie procesu, może spowodować utratę responsywności blendera -  tekstur i materiałów jest bardzo dużo i proces ten może być powolny - należy się uzbroić w cierpliwość i po prostu poczekać. Gorąco polecam tak spreparowany .blend zapisać sobie na przyszłość.** 
### Unpack Directory

Przed załadowaniem tekstur, blender musi rozpakować archiwa i skonwertować tekstury z formatu .rim do formatu obsługiwanego przez blendera - .png. **Unpack Directory** wskazuje tę lokalizację. W większości przypadków domyślne ustawienie ( **FFL Dir** - podfolder w katalogu z archiwami) jest ok, ale możesz je zmienić wg. upodobania na: 

* **Game Dir** - główny folder gry - przydaje się w sytuacjach, gdybyś chciał zobić z teksturami coś więcej. **Uwaga: jeżeli twoja instalacja zawiera już zmodowane pliki, to opcja ta je nadpisze**.
* **Custom Dir** - ręcznie wskazuje lokalizacje

### Build Texture Galery

Przycisk wygeneruje dodatkową scenę w projekcie pliku .blend. Służy ona do inspekcji zaimportowanych materiałów i jako galeria do szybszej orientacji w zaciągniętych zasobach. Nie jest wymagana do pracy, ale przydaje się ją mieć ;-)

![](../img/mat_gallery.jpg)

### Clear Texture Library

Gdyby wystąpiła potrzeba pozbycia się wcześniej zaciągniętych zasobów do pliku .blend, to można użyć tego przycisku, aby je usunąć. 

### Load Shapes

Ten przycisk zadziała jedynie wtedy, kiedy we wskazanym katalogu gry znajduje się folder **"shape_rifs"**. Domyślne instalacje gry go nie posiadają. 

**Archiwum z kształtami można zdobyć z oryginalnego "Fox Editing Tools".** Folder ten po rozpakowaniu jest archiwum roboczym wszystkich modeli dekoracyjnych użytych w grze. Jego posiadanie znacząco ułatwia pracę nad własną zawartością. 
Po pobraniu Fox Modding Tools należy rozpakować archiwum **"shape_rifs.zip"** do głównego folderu gry - np: **"#:\Steam\steamapps\common\Aliens versus Predator Classic\shape_rifs".** 

Jeżeli folder jest już dostępny do wduszenie **Load Shapes** utworzy nową scenę w otwartym pliku .blend w której pojawią się wszystkie modele gry używane wewnątrz oryginalnych poziomów.

![](../img/shapes.png)

Samo **Fox Editing Tools** należy samemu wyszukać w Internecie i je pobrać. Extension go nie posiada i nie będzie go zawierał z powodów licencyjnych.

---
## Quick Start

Poniżej szybki przepis na podstawowy custom level:

1. Wymodeluj pomieszczenie z box o odwróconych faces albo dodaj podstawowy moduł z menu: **Add => AvP => Modules => Room**

![](../img/room.png)

2. Przeskaluj go tak, aby miał sensowną wielkość (w przykładzie 10x8x4m), przypisz mu materiały z wcześniej zaimportowanej biblioteki, oraz wygeneruj mappowanie UV wg. uznania (w przykładzie poniżej ściany mają teksturę klifu, a room używa Cube Projection):

![](../img/basic_module.png)

3. Dodaj spawn point z menu: **Add => AvP => Multiplayer Spawn**

![](../img/spawnpoint.png)

4. Do kompletu przydaje się jeszcze mieć **"Global Generator Data"** z menu: **AvP => Gameplay**. W przykładowym eksporcie nie dodajemy botów, ale jakbyś chciał je mieć to musisz mieć jeden globalny generator oraz więcej zlinkowanych modułów niż jeden.

![](../img/globalgenerator.png)

5. Tak spreparowany level powinien się już wyeksportować, ale aby można było w nim coś zobaczyć, to warto dodać point light i ustawić ambient:

![](../img/pointlight.png)

![](../img/ambient.png)

Zarówno ambient (zakładka world) jak i point light są typowymi obiektami blendera i nie wymagają specjalnego traktowania. 
**Warto je jednak ustawić jaśniejsze niż wychodzi to z podglądu Eevee. Rozstrzał w interpretacjach świateł między Eevee, a grą to wciąż coś co wymaga pracy i z czym walczę.** 

6. Przed eksportem warto uruchomić walidację i zobaczyć co nam ona powie o obecnej scenie: **Add => AvP => Validate**. Skrypt nie jest perfekcyjny, ale powinien wyłapać najczęstsze błędy. 

![](../img/validate.png)

7. Na koniec pozostaje eksport: **File => Export => Aliens vs Predator RIF**. Plik należy zapisać do folderu **avp_rifs\custom** - bez tego w grze nie pojawi się na liście map do wyboru.

![](../img/avp_export.png)

8. Mapa powinna się uruchomić zarówno jako skrimach jak i jako multiplayer. Gratulacje! Właśnie stałeś się level designerem ;-)

![](../img/ingame_menu.jpg)

![](../img/ingame.jpg)

### Parę Ważnych Zasad

* Każdy room w AvP musi być modułem tj:
	* Geometria "pokoi" jest obiektem typu **"Module"** (jest domyślnie tworzona jako ten typ, ale można to zmienić na zakładce objects - więcej o tym pełnym manual).
	* Moduły muszą być oteksturowane - bez nich nie będą się renderowały w grze.
		* Przypisywane w blenderze materiały są jedynie eksportowane jako ścieżki do tekstur znajdujących się w archiwach .FFL Kluczowa jest tu nazwa materiału - **nie wolno ich modyfikować!**
		* Sama modyfikacja shaderów nie ma znaczenia dla eskportera, gdyż są one używane jedynie poglądowo dla blendera i nie są używane przez grę.
	* Boxy modułów nie mogą się nakładać i przecinać. Engine gry jest bardzo humorzasty jeśli chodzi o obsługę ich błędów. Jeżeli ten warunek nie będzie spełniony, próba załadowania poziomu skończy się crashem. Nie jest to problem eksportera, lecz samej gry. 
		* Moduły mogą się za to stykać.
	* Moduły są używane w grze do generowania kolizji, nawigacji oraz kalkulacji cullingu), więc nie są one opcjonalne! 
	* Jeżeli level posiada więcej niż jeden moduł, to do prawidłowego działania muszą być one linkowane (można to zrobić automatycznie przy eksporcie, konstruując hierarchię w Outliner lub poprzez dodawanie pozycji na liście na zakładce Object)

---
## Manual 

Pełną dokumentację można przeczytać pod adresem: [BlendAvP Wiki](https://github.com/AdiJager/BlendAvP/wiki)

---
## Credits

Moderator Projektu - AdiJager 
Generator Kodu: Deep Seek Flash 4.1

Specjalne podziękowania dla oryginalnych developerów gry, za stworzenie najbardziej zajebistego FPS-a wszechczasów wciąż wartego moddowania, mimio upływu przeszło dwudziestu lat. Podwójne podziękowania za upublicznienie kodu źródłowego gry, gdyż bez niego projekt eksportera nie byłby możliwy.

---
## Licencja

Eksporter nie używa żadnych assetów gry, a sam pythonowy kod blender extension jest reinterpretacją oryginalnych źródeł formatu RIF gry. Źródło extension publikowane jest na zasadach zgodnych z licencją **GPL-3.0-or-later**.