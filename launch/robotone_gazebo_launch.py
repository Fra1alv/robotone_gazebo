import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription, RegisterEventHandler
from launch.event_handlers import OnProcessExit
from launch.conditions import IfCondition
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import Command, LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare
from ros_gz_bridge.actions import RosGzBridge


def generate_launch_description():
    # Declare launch arguments
    # logger = LaunchConfiguration('log_level')

    joystick_launch_file = os.path.join(
        get_package_share_directory('robotone_joystick'),
        'launch',
        'robotone_joystick_launch.py'
    )

    teleop_launch_file = os.path.join(
        get_package_share_directory('robotone_teleop'),
        'launch',
        'robotone_teleop_launch.py'
    )

    urdf_path = PathJoinSubstitution([
        FindPackageShare('robotone_description'),
        'urdf',
        'robotone.urdf.xacro'
    ])

    world_path = PathJoinSubstitution([
        FindPackageShare('robotone_gazebo'),
        'worlds',
        'depot_world.sdf'
    ])

    config_file_path = PathJoinSubstitution([
        FindPackageShare('robotone_gazebo'),
        'config',
        'gazebo_config.yaml'
    ])

    rviz_config_path = PathJoinSubstitution([
        FindPackageShare('robotone_visualization'),
        'rviz',
        'robotone_config.rviz'
    ])

    # Declare launch arguments for flexibility
    ld = LaunchDescription([
        DeclareLaunchArgument(
            name='log_level',
            default_value='info',
            description='Logging level (info or debug)'
        ),

        DeclareLaunchArgument(
            name='joystick',
            default_value='true',
            description='Launch joystick'
        ),

        DeclareLaunchArgument(
            name='teleop',
            default_value='true',
            description='Launch teleop'
        ),

        DeclareLaunchArgument(
            name='urdf',
            default_value=urdf_path,
            description='URDF path'
        ),
        DeclareLaunchArgument(
            name='world',
            default_value=world_path,
            description='Define the world file for Gazebo'
        ),
        DeclareLaunchArgument(
            name='config',
            default_value=config_file_path,
            description='Bridge Gazebo ROS configuration file'
        ),
        DeclareLaunchArgument(
            name='rviz',
            default_value='true',
            description='Run rviz'
        ),
        DeclareLaunchArgument(
            name='publish_joints',
            default_value='true',
            description='Launch joint_states_publisher'
        ),
        DeclareLaunchArgument(
            name='use_sim_time',
            default_value='true',
            description='Use simulation time'
        ),
    ])

    # Joystick launch (if enabled)
    joystick_launch = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(joystick_launch_file),
        condition=IfCondition(LaunchConfiguration('joystick')),
        launch_arguments={
            'use_sim_time': LaunchConfiguration('use_sim_time'),
        }.items()
    )

    # Teleop launch (if enabled)
    teleop_launch = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(teleop_launch_file),
        condition=IfCondition(LaunchConfiguration('teleop')),
        launch_arguments={
            'use_sim_time': LaunchConfiguration('use_sim_time'),
        }.items()
    )

    # Clock bridge - CRITICAL for timing synchronization
    clock_bridge = Node(
        package='ros_gz_bridge',
        executable='parameter_bridge',
        arguments=[
            '/clock@rosgraph_msgs/msg/Clock[gz.msgs.Clock'
        ],
        output='screen',
        parameters=[{'use_sim_time': LaunchConfiguration('use_sim_time')}]
    )

    # Robot State Publisher
    robot_state_node = Node(
        package='robot_state_publisher',
        executable='robot_state_publisher',
        name='robot_state_publisher',
        parameters=[{
            'use_sim_time': LaunchConfiguration('use_sim_time'),
            'robot_description': Command(['xacro ', LaunchConfiguration('urdf')])
        }]
    )

    # Static transform publisher for base stability
    static_transform = Node(
        package='tf2_ros',
        executable='static_transform_publisher',
        arguments=['0', '0', '0', '0', '0', '0', 'base_link', 'base_footprint'],
        parameters=[{'use_sim_time': LaunchConfiguration('use_sim_time')}],
        output='screen'
    )

    # Bridge
    ros_gz_bridge = RosGzBridge(
        bridge_name='ros_gz_bridge',    
        config_file=config_file_path
    )


    # Gazebo Simulation
    gz_sim = IncludeLaunchDescription(
        PythonLaunchDescriptionSource([
            os.path.join(
                get_package_share_directory('ros_gz_sim'),
                'launch',
                'gz_sim.launch.py'
            )
        ]),
        launch_arguments={
            'gz_args': [
                '-r ',
                world_path
            ],
            'use_sim_time': LaunchConfiguration('use_sim_time'),
        }.items()
    )

    # Spawn the robot
    spawn_robotone = Node(
        package='ros_gz_sim',
        executable='create',
        arguments=['-name', 'robotone', '-topic', '/robot_description'],
        output='screen',
        parameters=[{'use_sim_time': LaunchConfiguration('use_sim_time')}]
    )

    # Spawn controllers
    joint_state_broadcaster = Node(
        package="controller_manager",
        executable="spawner",
        arguments=["joint_state_broadcaster", "--controller-manager",
        "/controller_manager", "--controller-manager-timeout", "60"],
        output="screen",
        parameters=[{'use_sim_time': LaunchConfiguration('use_sim_time')}]
    )

    diff_drive_controller = Node(
        package="controller_manager",
        executable="spawner",
        arguments=["diff_drive_controller", "--controller-manager", "/controller_manager",
                   "--controller-manager-timeout", "60"],
        output="screen",
        parameters=[{'use_sim_time': LaunchConfiguration('use_sim_time')}]  
    )

    joint_state_broadcaster_event_handler = RegisterEventHandler(
        event_handler=OnProcessExit(
            target_action=spawn_robotone,
            on_exit=[joint_state_broadcaster],
        )
    )

    diff_drive_controller_event_handler = RegisterEventHandler(
        event_handler=OnProcessExit(
            target_action=joint_state_broadcaster,
            on_exit=[diff_drive_controller],
        )
    )

    # RViz
    rviz_node = Node(
        package='rviz2',
        executable='rviz2',
        name='rviz2',
        output='screen',
        condition=IfCondition(LaunchConfiguration('rviz')),
        arguments=[
            '-d',
            rviz_config_path
        ],
        parameters=[{'use_sim_time': LaunchConfiguration('use_sim_time'),
                                 # Improved TF buffer settings
            'qos_overrides./tf_static.publisher.history': 'keep_all',
            'qos_overrides./tf.publisher.history': 'keep_all'}]
    )

    # Add all actions in proper order
    ld.add_action(joystick_launch)
    ld.add_action(teleop_launch)
    ld.add_action(clock_bridge)  # Add clock bridge FIRST
    ld.add_action(robot_state_node)
    ld.add_action(static_transform)  # Add static transform
    ld.add_action(ros_gz_bridge)
    ld.add_action(gz_sim)
    ld.add_action(spawn_robotone)
    ld.add_action(joint_state_broadcaster_event_handler)
    ld.add_action(diff_drive_controller_event_handler)
    ld.add_action(rviz_node)

    return ld
