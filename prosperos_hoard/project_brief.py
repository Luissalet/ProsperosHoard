"""Take a portable snapshot of a project's creative plan."""

from .store import NotFound, Store


def build(store: Store, project_id: str, lang: str = "en") -> dict:
    project = store.get_project(project_id)
    if project.get("deleted_at"):
        raise NotFound("project", project_id)

    cast = store.list_characters(project_id)
    boards = store.list_boards(project_id)
    cuts = [{key: cut[key] for key in ("id", "name", "aspect", "fps")}
            for cut in store.list_timelines(project_id)]
    levels = (("Encargo", "Reparto", "Tableros", "Cortes") if lang == "es"
              else ("Brief", "Cast", "Boards", "Cuts"))
    sections = [f"# {project['name']}"]
    if project.get("brief"):
        sections.append(f"## {levels[0]}\n\n{project['brief']}")
    if cast:
        lines = [f"- {member['name']}"
                 + (f" — {member['bio']}" if member.get("bio") else "") for member in cast]
        sections.append(f"## {levels[1]}\n\n" + "\n".join(lines))
    if boards:
        sections.append(f"## {levels[2]}")
        for board in boards:
            lines = [f"### {board['name']}"]
            lines.extend(f"{index}. {item['note']}" for index, item in enumerate(board["items"], 1)
                         if item.get("note"))
            sections.append("\n".join(lines))
    if cuts:
        lines = [f"- {cut['name']} ({cut['aspect']}, {cut['fps']} fps)" for cut in cuts]
        sections.append(f"## {levels[3]}\n\n" + "\n".join(lines))

    return {"project_id": project_id, "name": project["name"], "brief": project.get("brief"),
            "markdown": "\n\n".join(sections) + "\n", "cuts": cuts,
            "cast": [{"id": member["id"], "name": member["name"], "bio": member.get("bio")} for member in cast],
            "boards": [{"id": board["id"], "name": board["name"], "items": len(board["items"])} for board in boards],
            "counts": {"cast": len(cast), "boards": len(boards), "cuts": len(cuts)}}
