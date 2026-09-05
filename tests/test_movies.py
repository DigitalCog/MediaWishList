from fastapi.testclient import TestClient


def test_health_check(client: TestClient):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_list_movies_empty(client: TestClient):
    response = client.get("/movies")
    assert response.status_code == 200
    assert response.json() == []


def test_add_movie(client: TestClient):
    response = client.post("/movies", json={"title": "Dune", "year": 2021})
    assert response.status_code == 201
    data = response.json()
    assert data["title"] == "Dune"
    assert data["year"] == 2021
    assert data["id"] is not None
    assert data["added_at"] is not None


def test_add_movie_without_year(client: TestClient):
    response = client.post("/movies", json={"title": "Arrival"})
    assert response.status_code == 201
    assert response.json()["year"] is None


def test_add_movie_rejects_duplicate_title(client: TestClient):
    first = client.post("/movies", json={"title": "Dune"})
    assert first.status_code == 201

    response = client.post("/movies", json={"title": "dune"})
    assert response.status_code == 409
    assert len(client.get("/movies").json()) == 1


def test_list_movies_returns_newest_first(client: TestClient):
    client.post("/movies", json={"title": "First"})
    client.post("/movies", json={"title": "Second"})

    titles = [movie["title"] for movie in client.get("/movies").json()]
    assert titles == ["Second", "First"]


def test_get_movie(client: TestClient):
    created = client.post("/movies", json={"title": "Dune"}).json()

    response = client.get(f"/movies/{created['id']}")
    assert response.status_code == 200
    assert response.json()["title"] == "Dune"


def test_get_movie_not_found(client: TestClient):
    response = client.get("/movies/999")
    assert response.status_code == 404


def test_delete_movie(client: TestClient):
    created = client.post("/movies", json={"title": "Dune"}).json()

    response = client.delete(f"/movies/{created['id']}")
    assert response.status_code == 204
    assert client.get(f"/movies/{created['id']}").status_code == 404


def test_delete_movie_not_found(client: TestClient):
    response = client.delete("/movies/999")
    assert response.status_code == 404
