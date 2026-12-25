mod generators;
mod glb;
mod mesh_ops;
mod png;

use std::env;
use std::path::Path;
use std::process;

fn arg_value<'a>(args: &'a [String], flag: &str) -> Option<&'a str> {
    args.windows(2)
        .find(|w| w[0] == flag)
        .map(|w| w[1].as_str())
}

fn main() {
    let args: Vec<String> = env::args().collect();
    if args.iter().any(|a| a == "--version" || a == "-V") {
        println!("ultron-3d 0.1.0");
        return;
    }

    let sub = args.get(1).map(|s| s.as_str()).unwrap_or("");
    let res = match sub {
        "export-glb" => match arg_value(&args, "--spec") {
            Some(p) => generators::cmd_export_glb(Path::new(p)),
            None => Err("Missing --spec".to_string()),
        },
        "character-glb" => match arg_value(&args, "--spec") {
            Some(p) => generators::cmd_character_glb(Path::new(p)),
            None => Err("Missing --spec".to_string()),
        },
        "game-map" => match arg_value(&args, "--spec") {
            Some(p) => generators::cmd_game_map(Path::new(p)),
            None => Err("Missing --spec".to_string()),
        },
        "lod-collider" => match arg_value(&args, "--spec") {
            Some(p) => generators::cmd_lod_collider(Path::new(p)),
            None => Err("Missing --spec".to_string()),
        },
        _ => Err(format!("Unknown subcommand: {sub}")),
    };

    match res {
        Ok(val) => println!("{val}"),
        Err(err) => {
            eprintln!("{err}");
            process::exit(1);
        }
    }
}
