from models import CarListing


def test_car_listing_minimal():
    """Only _id and url are required — everything else is optional."""
    car = CarListing(listing_id=123, url="https://turbo.az/autos/123-test")
    assert car.listing_id == 123
    assert car.url == "https://turbo.az/autos/123-test"
    assert car.make is None
    assert car.price_azn is None
    assert car.image_urls == []
    assert car.credit_available is False


def test_car_listing_full():
    """All fields populated."""
    car = CarListing(
        listing_id=9919199,
        url="https://turbo.az/autos/9919199-audi-a6",
        slug="9919199-audi-a6",
        vin="1G1JF5SB7L4113657",
        make="Audi",
        model="A6",
        year=2025,
        body_type="Sedan",
        color="Ağ",
        engine_volume_l=2.0,
        engine_power_hp=195,
        fuel_type="Benzin",
        transmission="Avtomat (Robot)",
        drivetrain="Ön",
        mileage_km=0,
        is_new=True,
        seats=5,
        previous_owners=0,
        condition="Vuruğu yoxdur, rənglənməyib",
        market="Rəsmi diler",
        price_azn=135163,
        price_eur=68000,
        currency="EUR",
        credit_available=True,
        barter_available=True,
        city="Bakı",
        seller_name="Audi Azərbaycan",
        seller_type="salon",
        description="Tam Yeni Audi A6",
        image_urls=["https://turbo.azstatic.com/uploads/img.jpg"],
        view_count=41272,
        updated_date="11.04.2026",
        listing_number=9919199,
    )
    assert car.make == "Audi"
    assert car.price_eur == 68000
    assert car.vin == "1G1JF5SB7L4113657"
    assert len(car.image_urls) == 1


def test_car_listing_to_mongo_dict():
    """to_mongo_doc() should set _id to listing_id."""
    car = CarListing(listing_id=555, url="https://turbo.az/autos/555-bmw")
    doc = car.to_mongo_doc()
    assert doc["_id"] == 555
    assert "listing_id" not in doc
    assert doc["url"] == "https://turbo.az/autos/555-bmw"
