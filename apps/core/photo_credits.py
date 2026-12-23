"""Who made the photos in static/img/art, and under which licence.

Every photo is free to use. The CC BY licences ask for the name of the photographer, a link
and a note that the photo was changed: the page /photo-credits/ shows all three. A new photo
needs a line here, apps/core/tests/test_art.py checks that.
"""

from typing import NamedTuple


class Credit(NamedTuple):
    picture: str  # file name in static/img/art without .webp
    title: str
    author: str
    licence: str
    licence_url: str
    source: str

    @property
    def path(self) -> str:
        return f"img/art/{self.picture}.webp"


PHOTOS = [
    Credit(
        "strength",
        "Man lifting a heavy barbell",
        "Binyamin Mellish",
        "CC0",
        "https://creativecommons.org/publicdomain/zero/1.0/deed.en",
        "https://commons.wikimedia.org/wiki/File:Man_lifting_a_heavy_barbell.jpg",
    ),
    Credit(
        "plates",
        "2025 Skelton Gym Powerlifting Competition",
        "U.S. Air Force photo by Senior Airman Haiden Morris",
        "Public domain",
        "",
        "https://commons.wikimedia.org/wiki/File:2025_Skelton_Gym_Powerlifting_Competition_(9326219).jpg",
    ),
    Credit(
        "dumbbells",
        "Two Miles Ahead of the Curve: 86 MXSO Airman embraces new fitness standards",
        "U.S. Air Force photo by Airman 1st Class Paden Henry",
        "Public domain",
        "",
        "https://commons.wikimedia.org/wiki/File:Two_Miles_Ahead_of_the_Curve-_86_MXSO_Airman_embraces_new_fitness_standards_(9782534).jpg",
    ),
    Credit(
        "gym",
        "Fitness equipment in a modern gym with various machines and workout space during the morning hours",
        "Shixart1985",
        "CC BY 2.0",
        "https://creativecommons.org/licenses/by/2.0",
        "https://commons.wikimedia.org/wiki/File:Fitness_equipment_in_a_modern_gym_with_various_machines_and_workout_space_during_the_morning_hours.jpg",
    ),
    Credit(
        "gym-dumbbells",
        "Marines' voices echo, prompt new gym hours",
        "Lance Cpl. Jason Jimenez",
        "Public domain",
        "",
        "https://commons.wikimedia.org/wiki/File:Marines%27_voices_echo,_prompt_new_gym_hours_150927-M-AI083-067.jpg",
    ),
    Credit(
        "gym-barbell",
        "Olympic barbell at FIBO 2019 in Cologne, Germany",
        "dronepicr",
        "CC BY 2.0",
        "https://creativecommons.org/licenses/by/2.0",
        "https://commons.wikimedia.org/wiki/File:Olympic_barbell_at_FIBO_2019_in_Cologne,_Germany_(47952458387).jpg",
    ),
    Credit(
        "gym-racks",
        "Baldwin Wallace Packard Athletic Center",
        "Erik Drost",
        "CC BY 2.0",
        "https://creativecommons.org/licenses/by/2.0",
        "https://commons.wikimedia.org/wiki/File:Baldwin_Wallace_Packard_Athletic_Center_(10240204415).jpg",
    ),
    Credit(
        "gym-treadmills",
        "Treadmills",
        "Wikideas1",
        "CC0",
        "https://creativecommons.org/publicdomain/zero/1.0/deed.en",
        "https://commons.wikimedia.org/wiki/File:Treadmills.webp",
    ),
    Credit(
        "gym-balls",
        "New Drawsko Pomorskie Training Area Gym",
        "U.S. Army National Guard photo by Capt. Lena Witham",
        "Public domain",
        "",
        "https://commons.wikimedia.org/wiki/File:New_Drawsko_Pomorskie_Training_Area_Gym_(7411444).jpg",
    ),
    Credit(
        "kettlebell",
        "Omasali kettlebells",
        "Santeri Viinamäki",
        "CC BY 4.0",
        "https://creativecommons.org/licenses/by/4.0",
        "https://commons.wikimedia.org/wiki/File:Omasali_kettlebells.JPG",
    ),
    Credit(
        "rings",
        "Woman doing push-up on wooden terrace near lake",
        "Nenad Stojkovic",
        "CC BY 2.0",
        "https://creativecommons.org/licenses/by/2.0",
        "https://commons.wikimedia.org/wiki/File:Woman_doing_push-up_on_wooden_terrace_near_lake.jpg",
    ),
    Credit(
        "cycle",
        "Stages Indoor Bikes auf der FIBO 2019 in Köln, Deutschland",
        "dronepicr",
        "CC BY 2.0",
        "https://creativecommons.org/licenses/by/2.0",
        "https://commons.wikimedia.org/wiki/File:Stages_Indoor_Bikes_auf_der_FIBO_2019_in_K%C3%B6ln,_Deutschland_(47952473223).jpg",
    ),
    Credit(
        "yoga",
        "Woman in sports clothes holding a joga mat",
        "Shixart1985",
        "CC BY 2.0",
        "https://creativecommons.org/licenses/by/2.0",
        "https://commons.wikimedia.org/wiki/File:Woman_in_sports_clothes_holding_a_joga_mat.jpg",
    ),
    Credit(
        "dance",
        "US Army 52862 Zumba adds Latin dance to fitness routine",
        "Brittany Carlson (USAG Stuttgart)",
        "Public domain",
        "",
        "https://commons.wikimedia.org/wiki/File:US_Army_52862_Zumba_adds_Latin_dance_to_fitness_routine.jpg",
    ),
    Credit(
        "boxing",
        "Tulane University Reily Center Boxer",
        "Tulane Public Relations",
        "CC BY 2.0",
        "https://creativecommons.org/licenses/by/2.0",
        "https://commons.wikimedia.org/wiki/File:Tulane_University_Reily_Center_Boxer.jpg",
    ),
    Credit(
        "recovery",
        "Foam rolling on back",
        "PTPioneer",
        "CC BY 2.0",
        "https://creativecommons.org/licenses/by/2.0",
        "https://commons.wikimedia.org/wiki/File:Foam_rolling_on_back.jpg",
    ),
    Credit(
        "stretch",
        "Back view of a woman performing a stretching exercise for the spine",
        "Shixart1985",
        "CC BY 2.0",
        "https://creativecommons.org/licenses/by/2.0",
        "https://commons.wikimedia.org/wiki/File:Back_view_of_a_woman_performing_a_stretching_exercise_for_the_spine.jpg",
    ),
    Credit(
        "hiit",
        "Scott Webb 2015-06-17",
        "Scott Webb",
        "CC0",
        "https://creativecommons.org/publicdomain/zero/1.0/deed.en",
        "https://commons.wikimedia.org/wiki/File:Scott_Webb_2015-06-17_(Unsplash).jpg",
    ),
    Credit(
        "cardio",
        "Young blonde woman running on a treadmill in the gym closeup",
        "Shixart1985",
        "CC BY 2.0",
        "https://creativecommons.org/licenses/by/2.0",
        "https://commons.wikimedia.org/wiki/File:Young_blonde_woman_running_on_a_treadmill_in_the_gym_closeup.jpg",
    ),
    Credit(
        "trophy",
        "Premiación del XXXV Maratón de la CDMX 2017",
        "Gobierno CDMX",
        "CC0",
        "https://creativecommons.org/publicdomain/zero/1.0/deed.en",
        "https://commons.wikimedia.org/wiki/File:Premiaci%C3%B3n_del_XXXV_Marat%C3%B3n_de_la_CDMX_2017_-i---i-_(36735743391).jpg",
    ),
    Credit(
        "sauna",
        "Tamminiemi sauna interior",
        "Ypsilon from Finland",
        "CC0",
        "https://creativecommons.org/publicdomain/zero/1.0/deed.en",
        "https://commons.wikimedia.org/wiki/File:Tamminiemi_sauna_interior.jpg",
    ),
    Credit(
        "bands",
        "Attractive young woman have exercise with tape in the gym. Sport gym concept",
        "Nenad Stojkovic",
        "CC BY 2.0",
        "https://creativecommons.org/licenses/by/2.0",
        "https://commons.wikimedia.org/wiki/File:Attractive_young_woman_have_exercise_with_tape_in_the_gym._Sport_gym_concept.jpg",
    ),
    Credit(
        "whey",
        "Woman measures protein powder into a shaker cup in a kitchen setting while preparing for a workout",
        "Shixart1985",
        "CC BY 2.0",
        "https://creativecommons.org/licenses/by/2.0",
        "https://commons.wikimedia.org/wiki/File:Woman_measures_protein_powder_into_a_shaker_cup_in_a_kitchen_setting_while_preparing_for_a_workout.jpg",
    ),
    Credit(
        "shake",
        "Person prepares a protein shake in a modern kitchen with water and containers nearby",
        "Shixart1985",
        "CC BY 2.0",
        "https://creativecommons.org/licenses/by/2.0",
        "https://commons.wikimedia.org/wiki/File:Person_prepares_a_protein_shake_in_a_modern_kitchen_with_water_and_containers_nearby.jpg",
    ),
    Credit(
        "coffee",
        "Coffee with cream",
        "Jared Tarbell",
        "CC BY 2.0",
        "https://creativecommons.org/licenses/by/2.0",
        "https://commons.wikimedia.org/wiki/File:Coffee_with_cream.jpg",
    ),
    Credit(
        "chai",
        "Annie Spratt 2016-03-24",
        "Annie Spratt",
        "CC0",
        "https://creativecommons.org/publicdomain/zero/1.0/deed.en",
        "https://commons.wikimedia.org/wiki/File:Annie_Spratt_2016-03-24_(Unsplash).jpg",
    ),
    Credit(
        "dal",
        "Dal palak casserole",
        "P1898",
        "CC BY 4.0",
        "https://creativecommons.org/licenses/by/4.0",
        "https://commons.wikimedia.org/wiki/File:Dal_palak_casserole.jpg",
    ),
    Credit(
        "curry",
        "Chicken curry Trivandrum",
        "Abhilashsnair",
        "CC0",
        "https://creativecommons.org/publicdomain/zero/1.0/deed.en",
        "https://commons.wikimedia.org/wiki/File:Chicken_curry_Trivandrum.jpg",
    ),
    Credit(
        "oats",
        "Banana oatmeal 2",
        "Shisma",
        "CC BY 4.0",
        "https://creativecommons.org/licenses/by/4.0",
        "https://commons.wikimedia.org/wiki/File:Banana_oatmeal_2.jpg",
    ),
    Credit(
        "veg",
        "Darjeeling, India, Indian Thali meal",
        "Vyacheslav Argenberg",
        "CC BY 4.0",
        "https://creativecommons.org/licenses/by/4.0",
        "https://commons.wikimedia.org/wiki/File:Darjeeling,_India,_Indian_Thali_meal.jpg",
    ),
    Credit(
        "nutrition",
        "Jajka na miękko-02",
        "a_b_normal123",
        "CC BY 2.0",
        "https://creativecommons.org/licenses/by/2.0",
        "https://commons.wikimedia.org/wiki/File:Jajka_na_mi%C4%99kko-02.jpg",
    ),
]

# Drawn for this site: the shop needs photos of its own goods here.
DRAWINGS = {"belt", "creatine", "shaker", "straps", "tee"}
