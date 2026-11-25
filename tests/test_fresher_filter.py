from jobspy.storage import classify_fresher_eligibility


def test_fresher_confirmed():
    assert (
        classify_fresher_eligibility("Graduate Engineer Trainee - Java") == "confirmed"
    )
    assert (
        classify_fresher_eligibility(
            "Software Engineer", description="We are hiring freshers 2024 passout"
        )
        == "confirmed"
    )
    assert classify_fresher_eligibility("Software Developer Intern") == "confirmed"
    assert (
        classify_fresher_eligibility(
            "Junior Java Developer", experience_range="0 - 1 Yrs"
        )
        == "confirmed"
    )


def test_senior_experienced():
    assert classify_fresher_eligibility("Senior Software Engineer") == "experienced"
    assert classify_fresher_eligibility("Lead Backend Architect") == "experienced"
    assert (
        classify_fresher_eligibility("Software Developer", experience_range="5 - 8 Yrs")
        == "experienced"
    )
    assert (
        classify_fresher_eligibility("Principal Full Stack Engineer") == "experienced"
    )


def test_fresher_likely():
    assert classify_fresher_eligibility("Associate Software Engineer") == "likely"
    assert classify_fresher_eligibility("Junior Developer") == "likely"


def test_fresher_unknown():
    assert classify_fresher_eligibility("Python Developer") == "unknown"
